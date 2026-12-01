// Bounded startup/reset safety checks. Full transaction checks are in flash_tb.
// Not an analog/metastability or complete transaction/liveness proof.
module flash_formal;
    reg pclk=0;
    always @($global_clock) pclk <= !pclk;
    (* anyconst *) reg [8:0] reset_at;
    (* anyconst *) reg [3:0] reset_width;
    reg [9:0] global_tick=0;
    wire presetn=!(global_tick<6 || (global_tick>=reset_at && global_tick<({1'b0,reset_at}+reset_width)));
    (* anyseq *) reg spi_miso;
    (* anyseq *) reg choose_request;
    (* anyseq *) reg [21:0] choose_address;
    reg psel=0, penable=0;
    reg [31:0] paddr=32'h40000000;
    wire pready, pslverr, irq, sck, mosi;
    wire [1:0] cs;
    wire [31:0] prdata;
    spi_flash dut(.pclk, .presetn, .paddr, .psel, .penable,
        .pwrite(1'b0), .pwdata(32'b0), .pwstrb(4'b0),
        .pready, .prdata, .pslverr, .spi_clk(sck), .spi_cs(cs),
        .spi_mosi(mosi), .spi_miso, .spi_irq_out(irq));

    // A legal APB master. Requests are arbitrary, held until a real handshake.
    reg completed=0;
    always @(posedge pclk or negedge presetn)
        if(!presetn) completed<=0;
        else completed<=psel && penable && pready;
    always @(negedge pclk or negedge presetn) begin
        if(!presetn) begin psel<=0; penable<=0; end
        else if(!psel || completed) begin
            psel<=choose_request; penable<=0;
            paddr<={8'h40,choose_address,2'b00};
        end else penable<=1;
    end

    reg [5:0] startup=0;
    reg past_valid=0;
    reg outstanding=0;
    reg [9:0] age=0;
    reg [4:0] high_cs_ticks=31;
    reg [3:0] high_sck_ticks=0;
    reg [3:0] since_reset=15;
    always @($global_clock) begin
        if(global_tick<1023) global_tick<=global_tick+1;
        assume(reset_width>0);
        past_valid<=1;
        if(startup<63) startup<=startup+1;
        if(!presetn) begin outstanding<=0; age<=0; since_reset<=0; end
        else begin
            if(since_reset<15) since_reset<=since_reset+1;
            if(past_valid && pclk && !$past(pclk)) begin
                if(psel && !penable) begin outstanding<=1; age<=0; end
                if(psel && penable && pready) outstanding<=0;
                if(outstanding) age<=age+1;
            end
        end
        if(cs[0]) begin
            if(high_cs_ticks<31) high_cs_ticks<=high_cs_ticks+1;
        end else high_cs_ticks<=0;
        if(sck) high_sck_ticks<=high_sck_ticks+1;
        else high_sck_ticks<=0;
        if(past_valid && startup>=20) begin
            assert(cs[1] && !irq && !pslverr);
            if(presetn && pclk && !$past(pclk) && pready)
                assert(outstanding && psel && penable);
            if(!sck && $past(sck)) assert(high_sck_ticks>=2);
            if(!cs[0] && $past(cs[0])) assert(high_cs_ticks>=8);
            if(since_reset>=4 && since_reset<=8) assert(!sck && cs[0] && !pready);
            cover(!presetn && $past(sck));
        end
    end
endmodule
