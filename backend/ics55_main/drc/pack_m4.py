"""Pack dummy rectangles at 5 nm granularity in a bounded cold region."""

import klayout.db as k

UNIT = 5
SIZE = 100000 // UNIT
DIM = ((1000, 1000), (220, 890), (890, 220))
SPACING = (300, 250, 250)


def cover(xmin, xmax):
    xmin = max(xmin, 0)
    xmax = min(xmax, SIZE)
    return ((1 << (xmax - xmin)) - 1) << xmin if xmax > xmin else 0


def anchors(keepout, width, height):
    """Return a bitset of legal tile origins for each row of the 5 nm grid."""
    width, height = width // UNIT, height // UNIT
    blocked = keepout.decompose_trapezoids_to_region()
    legal = [cover(0, SIZE - width + 1)] * (SIZE - height + 1)
    for poly in blocked.each():
        assert poly.is_box()
        b = poly.bbox()
        x1, y1 = b.left // UNIT, b.bottom // UNIT
        x2, y2 = -(-b.right // UNIT), -(-b.top // UNIT)
        mask = ~cover(x1 - width + 1, x2)
        for y in range(max(0, y1 - height + 1), min(len(legal), y2)):
            legal[y] &= mask
    return legal


def sweep(legal, width, height, distance):
    """Greedily place non-overlapping tiles, testing allowed anchors left to right."""
    w, h, gap = width // UNIT, height // UNIT, distance // UNIT
    # Track blocked anchor columns with expiry at the first reusable row.
    busy = 0
    expiry = {}
    tiles = k.Region()
    for y, available in enumerate(legal):
        if y in expiry:
            del expiry[y]
            busy = 0
            for mask in expiry.values():
                busy |= mask
        allowed = available & ~busy
        chosen = 0
        while allowed:
            x = (allowed & -allowed).bit_length() - 1
            tiles.insert(k.Box(x * UNIT, y * UNIT, x * UNIT + width, y * UNIT + height))
            mask = cover(x - w - gap + 1, x + w + gap)
            chosen |= mask
            allowed &= ~mask
        # An x column can be covered by more than one active interval.
        if chosen:
            busy |= chosen
            expiry[y + h + gap] = chosen
    return tiles


def fill(boundary, active, excluded, kept, order):
    filled = k.Region()
    shapes = {}
    for idx in order:
        width, height = DIM[idx]
        blocked = active.sized(3000 if idx == 0 else 300) + excluded + kept.sized(300)
        blocked += filled.sized(SPACING[idx])
        if idx and 0 in shapes:
            blocked += shapes[0].sized(300)
        occupied = (blocked & boundary).merged()
        tiles = sweep(anchors(occupied, width, height), width, height, SPACING[idx])
        assert (tiles & occupied).is_empty()
        filled += tiles
        shapes[idx] = tiles
    return shapes


def region(top, idx, frame):
    if idx is None:
        return k.Region()
    return (
        k.Region(top.begin_shapes_rec_overlapping(idx, frame)) & k.Region(frame)
    ).merged()


def repack(layout, x, y):
    top = layout.top_cell()
    assert top.name == "rv32_soc" and layout.dbu == 0.001
    box = k.Box(x, y, x + 100000, y + 100000)
    # Restrict local repacking to interior windows. The outer windows retain
    # the original, boundary-clipped fill even if their gradient is open.
    if min(box.left, box.bottom, 1200000 - box.right, 1200000 - box.top) < 2520:
        return {"x": x, "y": y, "status": "EDGE_UNCHANGED"}
    clip = box.enlarged(3500, 3500)
    move = k.Trans(-x, -y)
    area = k.Region(box).transformed(move)
    metal, old, deny = [
        region(top, layout.find_layer(84, p), clip).transformed(move) for p in (1, 2, 3)
    ]
    # A tile straddling a window edge can block a whole row inside it.
    # Only rebuild dummy tiles touching the window and its spacing halo.
    halo = box.enlarged(300, 300)
    keep = old.not_interacting(area.sized(300))
    best = (old & area).area()
    before = best
    selection = None
    for order in ((0, 1, 2), (0, 2, 1)):
        for turn in range(4):
            orient = k.Trans(
                turn,
                False,
                100000 if turn in (1, 2) else 0,
                100000 if turn in (2, 3) else 0,
            )
            groups = fill(
                area,
                metal.transformed(orient),
                deny.sized(2000).transformed(orient),
                keep.transformed(orient),
                order,
            )
            proposal = (groups[0] + groups[1] + groups[2]).transformed(
                orient.inverted()
            )
            total = proposal.area() + (keep & area).area()
            if total > best:
                selection = proposal
                best = total
    if selection is None:
        return {"x": x, "y": y, "status": "NO_IMPROVEMENT"}
    assert selection.not_inside(area).is_empty()
    assert (selection & keep.sized(300)).is_empty()
    indices = {
        size: layout.cell("PV_DM_84" + suffix).cell_index()
        for size, suffix in zip(DIM, ("", "_V", "_H"))
    }
    for inst in list(top.each_inst()):
        if inst.cell_index not in indices.values() or not inst.bbox().touches(halo):
            continue
        index = inst.cell_index
        local = inst.cell.bbox()
        saved = [
            t
            for t in inst.cell_inst.each_trans()
            if not local.transformed(t).touches(halo)
        ]
        inst.delete()
        for transform in saved:
            top.insert(k.CellInstArray(index, transform))
    for poly in selection.each():
        assert poly.is_box()
        b = poly.bbox()
        top.insert(
            k.CellInstArray(
                indices[b.width(), b.height()], k.Trans(x + b.left, y + b.bottom)
            )
        )
    current = region(top, layout.find_layer(84, 2), clip).transformed(move)
    assert (current ^ (keep + selection)).is_empty()
    return dict(x=x, y=y, status="REPACKED", before_nm2=before, after_nm2=best)
