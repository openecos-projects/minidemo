// Reusable APB4 single-lane SPI Flash controller, CSR ABI version 2.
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
    (* async_reg="true" *) logic [7:0] command_reset_pipe;
    logic [7:0] reset_recovery;
    logic reset_recovery_active;
    logic command_reset_force;
    wire reset_active=reset_pipe[7] || reset_recovery_active;
    always_ff @(posedge pclk or negedge presetn)
        if(!presetn) reset_pipe<=8'hff;
        else reset_pipe<={reset_pipe[6:0],1'b0};
    always_ff @(negedge pclk or negedge presetn)
        if(!presetn) command_reset_pipe<=8'hff;
        else command_reset_pipe<={command_reset_pipe[6:0],1'b0};
    // Cover the longest programmed half-cycle before forcing a known idle
    // state. This also removes power-up X feedback in a mapped gate netlist.
    always_ff @(posedge pclk)
        if(reset_pipe[7]) begin reset_recovery<=255;reset_recovery_active<=1;end
        else if(reset_recovery!=0) begin
            reset_recovery<=reset_recovery-1'b1;
            if(reset_recovery==1) reset_recovery_active<=0;
        end else reset_recovery_active<=0;
    // After >=259 PCLKs, even the longest legal command half-pulse has ended.
    // A final unconditional clear also resolves gate-level power-up X feedback
    // in the pulse-preserving abort path before APB recovery completes.
    always_ff @(posedge pclk)
        if(reset_pipe[7]) command_reset_force<=0;
        else command_reset_force<=reset_recovery==4;

    logic [31:0] read_config, command_config;
    logic [7:0] read_divider, command_divider, cs_high_cycles;
    logic [7:0] read_cs, command_cs;
    logic [7:0] read_cs_mask, command_cs_mask;
    logic read_endian;
    logic command_busy_apb, command_held_apb;
    logic [127:0] tx_data;
    logic [7:0] gap_count;
    logic done_sticky, error_sticky, irq_pending, irq_legacy_ack, command_slot_open;
    logic command_start, command_release;
    logic manual_cs_released;
    logic command_idle_ready;
    logic command_first_mosi;
    logic [6:0] command_first_index_latched;
    logic [7:0] command_length_latched;
    logic manual_cs_eligible;
    logic manual_clock_owner;
    wire read_idle, read_ready, read_cs_n, read_sck, read_mosi;
    wire [31:0] read_data;
    wire command_busy, command_done, command_held, command_sck, command_mosi;
    wire [127:0] command_rx;
    wire [CS_COUNT-1:0] command_cs_n;
    wire [CS_COUNT-1:0] command_mask=command_cs_mask[CS_COUNT-1:0];
    wire csr_selected=(paddr-CSR_BASE)<32'h100;
    wire map_selected=(paddr-FLASH_BASE)<FLASH_BYTES;
    wire aligned=paddr[1:0]==0;
    wire command_idle_cpol=command_config[13] ? command_config[14] : command_config[9];
    wire [6:0] command_first_index=command_config[6:0]-7'd1;
    wire command_first_tx=command_config[10] ? tx_data[0] : tx_data[command_first_index];
    wire manual_cs_requested=!command_config[17] && !manual_cs_released && command_idle_ready &&
                             (owner_command || manual_cs_eligible);
    wire manual_cs_active=manual_cs_requested && (owner_command || manual_clock_owner);
    wire map_blocked=arb==DRAIN || arb==CMD_GAP || arb==COMMAND || manual_cs_requested;
    wire map_request=psel && map_selected && !csr_selected && aligned && !pwrite &&
                     read_config[0] && arb==FAST && !manual_cs_requested && !reset_active;
    wire read_flush=arb!=FAST || !read_config[0];
    wire command_available=(arb==FAST || command_slot_open);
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
    wire [31:0] read_mask_write=merge_bytes({24'b0,read_cs_mask},pwdata,pstrb);
    wire [31:0] command_mask_write=merge_bytes({24'b0,command_cs_mask},pwdata,pstrb);
    wire [31:0] strobed_write=merge_bytes(32'b0,pwdata,pstrb);
    wire csr_write_cycle=psel && penable && pwrite && csr_selected && aligned && !reset_active;
    wire status_write_ok=(strobed_write & 32'hffff_fff3)==0;
    wire read_cfg_write_ok=config_available && (read_cfg_write & 32'hff0000c8)==0;
    wire timing_write_ok=config_available && timing_write[23:16]>=5 && timing_write[31:24]==0;
    wire cs_write_ok=config_available && cs_write[31:16]==0 &&
                     {24'b0,cs_write[7:0]}<CS_COUNT && {24'b0,cs_write[15:8]}<CS_COUNT;
    wire cmd_cfg_write_ok=command_available && cmd_cfg_write[7:0]<=8'd128 &&
                           cmd_cfg_write[31:18]==0 &&
                           (!command_slot_open || ((cmd_cfg_write^command_config)&32'h0003_e700)==0);
    wire control_write_ok=(pstrb[0] ?
                           ((pwdata[1:0]==1 || pwdata[1:0]==2) &&
                            (!pwdata[0] || command_available) &&
                            (!pwdata[1] || (arb==COMMAND && command_slot_open) ||
                             (arb==FAST && read_idle && manual_cs_active))) : 1'b1) &&
                          (strobed_write & 32'hffff_fffc)==0;
    wire tx_write_ok=command_available;
    wire read_mask_write_ok=config_available && read_mask_write[31:CS_COUNT]==0;
    wire command_mask_write_ok=config_available && command_mask_write[31:CS_COUNT]==0;
    wire endian_write_ok=config_available && (strobed_write & 32'hffff_fffe)==0;
    wire [31:0] irq_cfg_strobed=merge_bytes(32'b0,pwdata,pstrb);
    wire apb_error_internal=psel && penable && !reset_active &&
        (!aligned || (csr_selected ? (csr_error || !csr_valid) :
         (!map_selected || pwrite || !read_config[0] || map_blocked)));

    function automatic [31:0] swap_bytes(input logic [31:0] value);
        swap_bytes={value[7:0],value[15:8],value[23:16],value[31:24]};
    endfunction

    always_comb begin
        csr_valid=1; csr_error=0; csr_data=0;
        case(csr_offset)
            8'h00: begin // ID, version
                csr_data=32'h5346_0200;
                if(pwrite) csr_error=1;
            end
            8'h04: begin // status, W1C done/error
                csr_data={26'b0,owner_command,command_held_apb,error_sticky,done_sticky,
                          (arb!=FAST || !read_idle),command_busy_apb};
                if(pwrite && (strobed_write & 32'hfffffff3)!=0) csr_error=1;
            end
            8'h08: begin // map config: enable, address32, stream, opcode, dummy
                csr_data=read_config;
                if(pwrite && !read_cfg_write_ok) csr_error=1;
            end
            8'h0c: begin // clock dividers / minimum deselect clocks
                csr_data={8'b0,cs_high_cycles,command_divider,read_divider};
                if(pwrite && !timing_write_ok) csr_error=1;
            end
            8'h10: begin // independently selectable CS for map and commands
                csr_data={16'b0,command_cs,read_cs};
                if(pwrite && !cs_write_ok) csr_error=1;
            end
            8'h14: begin // length 0/128 means 128; edge controls extend bits 13..17
                csr_data=command_config;
                if(pwrite && !cmd_cfg_write_ok) csr_error=1;
            end
            8'h18: begin // bit0 START, bit1 RELEASE; exactly one command
                if(pwrite && !control_write_ok) csr_error=1;
            end
            8'h1c: begin
                csr_data=32'h00028000 | CS_COUNT;
                if(pwrite) csr_error=1;
            end
            8'h20,8'h24,8'h28,8'h2c: begin
                csr_data=tx_data[csr_offset[3:2]*32+:32];
                if(pwrite && !tx_write_ok) csr_error=1;
            end
            8'h30,8'h34,8'h38,8'h3c: begin
                csr_data=command_rx[csr_offset[3:2]*32+:32];
                if(pwrite || command_busy_apb) csr_error=1;
            end
            8'h40: begin
                csr_data={24'b0,read_cs_mask};
                if(pwrite && !read_mask_write_ok) csr_error=1;
            end
            8'h44: begin
                csr_data={24'b0,command_cs_mask};
                if(pwrite && !command_mask_write_ok) csr_error=1;
            end
            8'h48: begin
                csr_data={31'b0,read_endian};
                if(pwrite && !endian_write_ok) csr_error=1;
            end
            8'h4c: begin
                csr_data={31'b0,irq_legacy_ack};
                if(pwrite && (irq_cfg_strobed & 32'hffff_fffe)!=0) csr_error=1;
            end
            default: begin csr_valid=0;csr_error=1;end
        endcase
    end
    always_comb begin
        pready=0; pslverr=apb_error_internal; prdata=0;
        if(psel && penable && !reset_active) begin
            if(!aligned) pready=1;
            // Explicit masks also cover READ_ENDIAN's own readback. This
            // avoids a Yosys 0.60 mux optimization issue when a selector is
            // simultaneously a data bit within a shared CSR mux.
            else if(csr_selected) begin
                pready=1;
                prdata=(swap_bytes(csr_data) & {32{read_endian}}) |
                       (csr_data & {32{!read_endian}});
            end
            else if(!map_selected || pwrite || !read_config[0] || map_blocked) pready=1;
            else begin
                pready=read_ready;
                prdata=(swap_bytes(read_data) & {32{read_endian}}) |
                       (read_data & {32{!read_endian}});
            end
        end
    end
    assign irq=irq_pending && !reset_active;
    wire [CS_COUNT-1:0] read_mask=read_cs_mask[CS_COUNT-1:0];
    // Register selection after arbitration. A combinational owner/index mux
    // can otherwise produce a spurious CS pulse even with both engines idle.
    always_ff @(negedge pclk)
        spi_cs_n<=manual_cs_active ? ~command_mask :
                  owner_command ? command_cs_n : (read_cs_n ? {CS_COUNT{1'b1}} : ~read_mask);
    assign spi_sck=(owner_command || manual_clock_owner) ? command_sck : read_sck;
    assign spi_mosi=(owner_command || manual_clock_owner) ? command_mosi : read_mosi;
    // Keep the command clock selected until the registered external CS has
    // actually risen. Otherwise RELEASE can switch to another CPOL while the
    // slave is still selected, creating one unintended serial clock edge.
    always_ff @(posedge pclk) begin
        if(reset_active) begin
            if(&spi_cs_n) manual_clock_owner<=0;
        end else if(manual_cs_requested) manual_clock_owner<=1;
        else if(&spi_cs_n) manual_clock_owner<=0;
    end

    always_ff @(posedge pclk) begin
        if(reset_active) command_idle_ready<=0;
        else if(csr_selected && psel && penable && pready && !csr_error && csr_valid && pwrite &&
                csr_offset==8'h14 &&
                (cmd_cfg_write[13] ? cmd_cfg_write[14] : cmd_cfg_write[9]) != command_idle_cpol)
            command_idle_ready<=0;
        else if(command_sck==command_idle_cpol) command_idle_ready<=1;
    end

    spi_flash_reader reader(
        .pclk, .reset_active, .address(paddr-FLASH_BASE), .request(map_request),
        .flush(read_flush),
        .opcode(read_config[15:8]), .dummy_cycles(read_config[23:16]),
        .mode(read_config[5:4]),
        .divider(read_divider), .cs_high_cycles, .address_32bit(read_config[1]),.stream_enable(read_config[2]),
        .ready(read_ready), .data(read_data), .idle(read_idle), .cs_n(read_cs_n),
        .sck(read_sck), .mosi(read_mosi), .miso(spi_miso));
    spi_flash_command #(.CS_COUNT(CS_COUNT)) command_engine(
        // The long recovery counter blocks APB and mapped reads. Reset release
        // is synchronized to the command engine's falling-edge clock phase.
        .pclk,.reset_active(command_reset_pipe[7]),.reset_force(command_reset_force),
        .start(command_start),.release_cs(command_release),
        .tx_data,.first_mosi(command_first_mosi),.first_index(command_first_index_latched),
        .bit_length(command_length_latched),.divider(command_divider),
        .mode(command_config[9:8]),.lsb_first(command_config[10]),.keep_cs(command_config[11]),
        .auto_cs(command_config[17]),.edge_override(command_config[13]),
        .cpol_cfg(command_config[14]),.tx_negedge_cfg(command_config[15]),.rx_negedge_cfg(command_config[16]),
        .select_mask(command_mask),.miso(spi_miso),.rx_data(command_rx),
        .busy(command_busy),.done(command_done),.held(command_held),
        .sck(command_sck),.mosi(command_mosi),.cs_n(command_cs_n));

    always_ff @(posedge pclk) begin
        command_start<=0;command_release<=0;
        if(reset_active) begin
            read_config<=32'h0008_0b05;command_config<=32'h0002_0008;
            read_divider<=0;command_divider<=1;cs_high_cycles<=8;
            read_cs<=0;command_cs<=0;read_cs_mask<=8'h01;command_cs_mask<=8'h01;
            read_endian<=0;tx_data<=0;
            command_busy_apb<=0;command_held_apb<=0;
            manual_cs_released<=0;
            manual_cs_eligible<=0;
            command_first_mosi<=0;
            command_first_index_latched<=0;
            command_length_latched<=8'd8;
            done_sticky<=0;error_sticky<=0;irq_pending<=0;irq_legacy_ack<=0;command_slot_open<=0;gap_count<=8;
            arb<=READ_GAP;
            // Do not switch the output mux until an aborting command has
            // safely deselected. Its divider can be much slower than PCLK.
            if(&command_cs_n) owner_command<=0;
        end else begin
            // The command engine's protocol state changes on PCLK's falling
            // edge. Mirror it here so APB status and read-data paths stay in
            // one clock phase; predict starts so a newly launched command is
            // never reported idle during its first half-cycle.
            command_busy_apb<=command_busy;
            command_held_apb<=command_held;
            manual_cs_eligible<=arb==FAST && read_cs_n;
            if(command_done) begin
                done_sticky<=1;
                if(command_config[12])irq_pending<=1;
                command_slot_open<=command_config[11] || !command_config[17];
            end else if(irq_legacy_ack && psel && penable && pready) irq_pending<=0;
            if(pready && apb_error_internal) error_sticky<=1;
            // Settle the CS index while deselected, before admitting a read.
            case(arb)
                DRAIN: if(read_idle && read_cs_n) begin arb<=CMD_GAP;gap_count<=cs_high_cycles;end
                CMD_GAP: if(gap_count!=0) gap_count<=gap_count-1'b1;
                         else begin
                             arb<=COMMAND;owner_command<=1;command_start<=1;
                             command_first_mosi<=command_first_tx;
                             command_first_index_latched<=command_first_index;
                             command_length_latched<=command_config[7:0]==0 ? 8'd128 : command_config[7:0];
                             command_busy_apb<=1;command_held_apb<=0;
                         end
                COMMAND: if(!command_busy_apb && !command_held_apb && !command_start) begin arb<=READ_GAP;gap_count<=cs_high_cycles;end
                RECONFIG: if(read_idle && read_cs_n) begin arb<=READ_GAP;gap_count<=cs_high_cycles;end
                READ_GAP: if((&command_cs_n) && read_cs_n) begin
                    if(gap_count!=0) gap_count<=gap_count-1'b1;
                    else begin owner_command<=0;arb<=FAST;manual_cs_eligible<=1;end
                end
                default: begin end
            endcase
            if(csr_write_cycle) begin
                case(csr_offset)
                    8'h04: if(status_write_ok && pstrb[0]) begin
                        if(pwdata[2]) begin done_sticky<=0;irq_pending<=0;end
                        if(pwdata[3]) error_sticky<=0;
                    end
                    8'h08: if(read_cfg_write_ok) begin read_config<=read_cfg_write;arb<=RECONFIG;manual_cs_eligible<=0;end
                    8'h0c: if(timing_write_ok) begin
                        read_divider<=timing_write[7:0];command_divider<=timing_write[15:8];
                        cs_high_cycles<=timing_write[23:16];arb<=RECONFIG;manual_cs_eligible<=0;
                    end
                    8'h10: if(cs_write_ok) begin
                        read_cs<=cs_write[7:0];command_cs<=cs_write[15:8];
                        read_cs_mask<=8'b1 << cs_write[7:0];command_cs_mask<=8'b1 << cs_write[15:8];
                        arb<=RECONFIG;manual_cs_eligible<=0;
                    end
                    8'h14: if(cmd_cfg_write_ok) command_config<=cmd_cfg_write;
                    8'h18: if(control_write_ok && pstrb[0]) begin
                        if(pwdata[0]) begin
                            done_sticky<=0;irq_pending<=0;
                            command_slot_open<=0;
                            manual_cs_released<=0;
                            if(arb==COMMAND) begin
                                command_start<=1;
                                command_first_mosi<=command_first_tx;
                                command_first_index_latched<=command_first_index;
                                command_length_latched<=command_config[7:0]==0 ? 8'd128 : command_config[7:0];
                                command_busy_apb<=1;command_held_apb<=0;
                            end
                            else begin arb<=DRAIN;manual_cs_eligible<=0;end
                        end
                        if(pwdata[1]) begin
                            command_release<=1;manual_cs_released<=1;command_slot_open<=0;command_held_apb<=0;
                            if(arb==FAST) begin arb<=READ_GAP;gap_count<=cs_high_cycles;manual_cs_eligible<=0;end
                        end
                    end
                    8'h40: if(read_mask_write_ok) begin read_cs_mask<=read_mask_write[7:0];read_cs<=0;arb<=RECONFIG;manual_cs_eligible<=0;end
                    8'h44: if(command_mask_write_ok) begin command_cs_mask<=command_mask_write[7:0];command_cs<=0;manual_cs_released<=0;arb<=RECONFIG;manual_cs_eligible<=0;end
                    8'h48: if(endian_write_ok && pstrb[0]) read_endian<=strobed_write[0];
                    8'h4c: if((irq_cfg_strobed & 32'hffff_fffe)==0 && pstrb[0])
                               irq_legacy_ack<=pwdata[0];
                    default: begin end
                endcase
            end
            // TX writes have a local validity rule. Avoid gating their data
            // path through the full CSR error mux, which includes the
            // half-cycle command-engine status path used by RX accesses.
            if(csr_write_cycle && tx_write_ok) begin
                case(csr_offset)
                    8'h20: tx_data[31:0]<=merge_bytes(tx_data[31:0],pwdata,pstrb);
                    8'h24: tx_data[63:32]<=merge_bytes(tx_data[63:32],pwdata,pstrb);
                    8'h28: tx_data[95:64]<=merge_bytes(tx_data[95:64],pwdata,pstrb);
                    8'h2c: tx_data[127:96]<=merge_bytes(tx_data[127:96],pwdata,pstrb);
                    default: begin end
                endcase
            end
            if(command_start)manual_cs_released<=0;
            if(csr_write_cycle && csr_offset==8'h14 && cmd_cfg_write_ok && cmd_cfg_write[17]!=command_config[17])
                manual_cs_released<=0;
        end
    end
endmodule
