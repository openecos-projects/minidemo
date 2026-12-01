// Reusable APB4 single-lane SPI Flash controller, CSR ABI version 1.
module spi_flash_ip #(
    parameter logic [31:0] FLASH_BASE=32'h3000_0000,
    parameter logic [31:0] FLASH_BYTES=32'h0100_0000,
    parameter logic [31:0] CSR_BASE=32'h1000_0000,
    parameter integer CS_COUNT=2
) (
    input logic pclk, presetn,
    input logic [31:0] paddr, pwdata,
    input logic [3:0] pstrb,
    input logic psel, penable, pwrite,
    output logic pready, pslverr,
    output logic [31:0] prdata,
    output logic spi_sck, spi_mosi,
    output logic [CS_COUNT-1:0] spi_cs_n,
    input logic spi_miso,
    output logic irq
);
    localparam [2:0] FAST=0, DRAIN=1, CMD_GAP=2, COMMAND=3, READ_GAP=4, RECONFIG=5;
    localparam integer CS_INDEX_BITS=CS_COUNT<=1 ? 1 : $clog2(CS_COUNT);
    initial begin
        if(CS_COUNT<1 || CS_COUNT>8) $error("CS_COUNT must be 1..8");
        if(FLASH_BASE[1:0]!=0 || FLASH_BYTES==0 || FLASH_BYTES[1:0]!=0 || CSR_BASE[7:0]!=0)
            $error("Align Flash to words and CSR to 256 bytes");
        if(({1'b0,FLASH_BASE}+{1'b0,FLASH_BYTES})>33'h100000000 ||
           ({1'b0,CSR_BASE}+33'h100)>33'h100000000) $error("Address window overflow");
        if({1'b0,CSR_BASE}<({1'b0,FLASH_BASE}+{1'b0,FLASH_BYTES}) &&
           {1'b0,FLASH_BASE}<({1'b0,CSR_BASE}+33'h100)) $error("Address windows overlap");
    end
    logic [2:0] arb;
    logic owner_command;
    (* async_reg="true" *) logic [7:0] reset_pipe;
    logic [7:0] reset_recovery;
    wire reset_active=reset_pipe[7] || reset_recovery!=0;
    wire reset_force=reset_recovery==1 && !reset_pipe[7];
    always_ff @(posedge pclk or negedge presetn)
        if(!presetn) reset_pipe<=8'hff;
        else reset_pipe<={reset_pipe[6:0],1'b0};
    // Cover the longest programmed half-cycle before forcing a known idle
    // state. This also removes power-up X feedback in a mapped gate netlist.
    always_ff @(posedge pclk)
        if(reset_pipe[7]) reset_recovery<=255;
        else if(reset_recovery!=0) reset_recovery<=reset_recovery-1'b1;

    logic [31:0] read_config, command_config;
    logic [7:0] read_divider, command_divider, cs_high_cycles;
    logic [7:0] read_cs, command_cs;
    logic [CS_INDEX_BITS-1:0] active_read_cs;
    logic [127:0] tx_data;
    logic [7:0] gap_count;
    logic done_sticky, error_sticky;
    logic command_start, command_release;
    wire read_idle, read_ready, read_cs_n, read_sck, read_mosi;
    wire [31:0] read_data;
    wire command_busy, command_done, command_held, command_sck, command_mosi;
    wire [127:0] command_rx;
    wire [CS_COUNT-1:0] command_cs_n;
    wire [CS_COUNT-1:0] command_mask={{(CS_COUNT-1){1'b0}},1'b1} << command_cs;
    wire csr_selected=(paddr-CSR_BASE)<32'h100;
    wire map_selected=(paddr-FLASH_BASE)<FLASH_BYTES;
    wire aligned=paddr[1:0]==0;
    wire map_blocked=arb==DRAIN || arb==CMD_GAP || arb==COMMAND;
    wire map_request=psel && map_selected && !csr_selected && aligned && !pwrite &&
                     read_config[0] && arb==FAST && !reset_active;
    wire read_flush=arb!=FAST || !read_config[0];
    wire command_available=(arb==FAST || (arb==COMMAND && !command_busy && command_held));
    wire config_available=arb==FAST && read_idle;
    wire [7:0] csr_offset=paddr[7:0]-CSR_BASE[7:0];
    logic csr_valid, csr_error;
    logic [31:0] csr_data;

    function automatic [31:0] merge_bytes(input logic [31:0] old_value,new_value,input logic [3:0] enables);
        for(integer b=0;b<4;b=b+1) merge_bytes[b*8+:8]=enables[b] ? new_value[b*8+:8] : old_value[b*8+:8];
    endfunction
    wire [31:0] read_cfg_write=merge_bytes(read_config,pwdata,pstrb);
    wire [31:0] cmd_cfg_write=merge_bytes(command_config,pwdata,pstrb);
    wire [31:0] timing_write=merge_bytes({8'b0,cs_high_cycles,command_divider,read_divider},pwdata,pstrb);
    wire [31:0] cs_write=merge_bytes({16'b0,command_cs,read_cs},pwdata,pstrb);
    wire [31:0] strobed_write=merge_bytes(32'b0,pwdata,pstrb);

    always_comb begin
        csr_valid=1; csr_error=0; csr_data=0;
        case(csr_offset)
            8'h00: begin // ID, version
                csr_data=32'h5346_0100;
                if(pwrite) csr_error=1;
            end
            8'h04: begin // status, W1C done/error
                csr_data={26'b0,owner_command,command_held,error_sticky,done_sticky,
                          (arb!=FAST || !read_idle),command_busy};
                if(pwrite && (strobed_write & 32'hfffffff3)!=0) csr_error=1;
            end
            8'h08: begin // map config: enable, address32, stream, opcode, dummy
                csr_data=read_config;
                if(pwrite && (!config_available || (read_cfg_write & 32'hff0000f8)!=0)) csr_error=1;
            end
            8'h0c: begin // clock dividers / minimum deselect clocks
                csr_data={8'b0,cs_high_cycles,command_divider,read_divider};
                if(pwrite && (!config_available || timing_write[23:16]<5 || timing_write[31:24]!=0)) csr_error=1;
            end
            8'h10: begin // independently selectable CS for map and commands
                csr_data={16'b0,command_cs,read_cs};
                if(pwrite && (!config_available || cs_write[31:16]!=0 || {24'b0,cs_write[7:0]}>=CS_COUNT || {24'b0,cs_write[15:8]}>=CS_COUNT)) csr_error=1;
            end
            8'h14: begin // length[7:0]=1..128, mode[9:8], lsb[10], hold[11], irq[12]
                csr_data=command_config;
                if(pwrite && (!command_available || cmd_cfg_write[7:0]==0 || cmd_cfg_write[7:0]>128 ||
                   cmd_cfg_write[31:13]!=0 || (command_held && cmd_cfg_write[10:8]!=command_config[10:8]))) csr_error=1;
            end
            8'h18: begin // bit0 START, bit1 RELEASE; exactly one command
                if(pwrite && pstrb[0] && ((pwdata[1:0]!=1 && pwdata[1:0]!=2) ||
                    (pwdata[0] && !command_available) ||
                    (pwdata[1] && !(arb==COMMAND && command_held && !command_busy)))) csr_error=1;
                if(pwrite && (strobed_write & 32'hfffffffc)!=0) csr_error=1;
            end
            8'h1c: begin
                csr_data=32'h00008000 | CS_COUNT;
                if(pwrite) csr_error=1;
            end
            8'h20,8'h24,8'h28,8'h2c: begin
                csr_data=tx_data[csr_offset[3:2]*32+:32];
                if(pwrite && !command_available) csr_error=1;
            end
            8'h30,8'h34,8'h38,8'h3c: begin
                csr_data=command_rx[csr_offset[3:2]*32+:32];
                if(pwrite || command_busy) csr_error=1;
            end
            default: begin csr_valid=0;csr_error=1;end
        endcase
    end
    always_comb begin
        pready=0; pslverr=0; prdata=0;
        if(psel && penable && !reset_active) begin
            if(!aligned) begin pready=1;pslverr=1;end
            else if(csr_selected) begin pready=1;pslverr=csr_error || !csr_valid;prdata=csr_data;end
            else if(!map_selected || pwrite || !read_config[0] || map_blocked) begin pready=1;pslverr=1;end
            else begin pready=read_ready;prdata=read_data;end
        end
    end
    assign irq=done_sticky && command_config[12] && !reset_active;
    wire [CS_COUNT-1:0] read_mask={{(CS_COUNT-1){1'b0}},1'b1} << active_read_cs;
    // Register selection after arbitration. A combinational owner/index mux
    // can otherwise produce a spurious CS pulse even with both engines idle.
    always_ff @(negedge pclk)
        spi_cs_n<=owner_command ? command_cs_n : (read_cs_n ? {CS_COUNT{1'b1}} : ~read_mask);
    assign spi_sck=owner_command ? command_sck : read_sck;
    assign spi_mosi=owner_command ? command_mosi : read_mosi;

    spi_flash_reader reader(
        .pclk, .reset_active, .address(paddr-FLASH_BASE), .request(map_request),
        .flush(read_flush),
        .opcode(read_config[15:8]), .dummy_cycles(read_config[23:16]),
        .divider(read_divider), .cs_high_cycles, .address_32bit(read_config[1]),.stream_enable(read_config[2]),
        .ready(read_ready), .data(read_data), .idle(read_idle), .cs_n(read_cs_n),
        .sck(read_sck), .mosi(read_mosi), .miso(spi_miso));
    spi_flash_command #(.CS_COUNT(CS_COUNT)) command_engine(
        .pclk,.reset_active,.reset_force,.start(command_start),.release_cs(command_release),
        .tx_data,.bit_length(command_config[7:0]),.divider(command_divider),
        .mode(command_config[9:8]),.lsb_first(command_config[10]),.keep_cs(command_config[11]),
        .select_mask(command_mask),.miso(spi_miso),.rx_data(command_rx),
        .busy(command_busy),.done(command_done),.held(command_held),
        .sck(command_sck),.mosi(command_mosi),.cs_n(command_cs_n));

    always_ff @(posedge pclk) begin
        command_start<=0;command_release<=0;
        if(reset_active) begin
            read_config<=32'h0008_0b05;command_config<=32'd8;
            read_divider<=0;command_divider<=1;cs_high_cycles<=8;
            read_cs<=0;command_cs<=0;tx_data<=0;
            done_sticky<=0;error_sticky<=0;gap_count<=8;
            arb<=READ_GAP;
            // Do not switch the output mux until an aborting command has
            // safely deselected. Its divider can be much slower than PCLK.
            if(&command_cs_n) owner_command<=0;
            if(read_cs_n) active_read_cs<=0;
        end else begin
            if(command_done) done_sticky<=1;
            if(psel && penable && pready && pslverr) error_sticky<=1;
            // Settle the CS index while deselected, before admitting a read.
            if(read_cs_n && arb!=FAST) active_read_cs<=read_cs[CS_INDEX_BITS-1:0];
            case(arb)
                DRAIN: if(read_idle && read_cs_n) begin arb<=CMD_GAP;gap_count<=cs_high_cycles;end
                CMD_GAP: if(gap_count!=0) gap_count<=gap_count-1'b1;
                         else begin arb<=COMMAND;owner_command<=1;command_start<=1;end
                COMMAND: if(!command_busy && !command_held && !command_start) begin arb<=READ_GAP;gap_count<=cs_high_cycles;end
                RECONFIG: if(read_idle && read_cs_n) begin arb<=READ_GAP;gap_count<=cs_high_cycles;end
                READ_GAP: if((&command_cs_n) && read_cs_n) begin
                    if(gap_count!=0) gap_count<=gap_count-1'b1;
                    else begin owner_command<=0;arb<=FAST;end
                end
                default: begin end
            endcase
            if(psel && penable && pready && !pslverr && csr_selected && pwrite) begin
                case(csr_offset)
                    8'h04: if(pstrb[0]) begin
                        if(pwdata[2]) done_sticky<=0;
                        if(pwdata[3]) error_sticky<=0;
                    end
                    8'h08: begin read_config<=read_cfg_write;arb<=RECONFIG;end
                    8'h0c: begin
                        read_divider<=timing_write[7:0];command_divider<=timing_write[15:8];
                        cs_high_cycles<=timing_write[23:16];arb<=RECONFIG;
                    end
                    8'h10: begin read_cs<=cs_write[7:0];command_cs<=cs_write[15:8];arb<=RECONFIG;end
                    8'h14: command_config<=cmd_cfg_write;
                    8'h18: if(pstrb[0]) begin
                        if(pwdata[0]) begin
                            done_sticky<=0;
                            if(arb==COMMAND) command_start<=1;
                            else arb<=DRAIN;
                        end
                        if(pwdata[1]) command_release<=1;
                    end
                    8'h20,8'h24,8'h28,8'h2c:
                        tx_data[csr_offset[3:2]*32+:32]<=merge_bytes(tx_data[csr_offset[3:2]*32+:32],pwdata,pstrb);
                    default: begin end
                endcase
            end
        end
    end
endmodule
