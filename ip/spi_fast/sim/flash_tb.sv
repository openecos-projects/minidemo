// Independent APB scoreboard and pin timing checks, including during reset.
// The unchanged ECOS N25Q model supplies command/address/data behavior.
module flash_tb #(parameter integer GATE=0, FAULT=0);
    timeunit 1ns;
    timeprecision 1ps;
    integer tclqv_ps=5000;
    integer half_ps=5000, seed=32'h13579bdf, random_reads=512;
    integer reset_offsets=164, phase_count=8, width_count=4, scenario=0;
    logic pclk=0, presetn=0, psel=0, penable=0, pwrite=0;
    logic [31:0] paddr=0, pwdata=0;
    logic [3:0] pwstrb=0;
    wire pready, dut_ready, pslverr, irq, sck, mosi;
    wire [31:0] prdata;
    wire [1:0] cs;
    wire dq0, dq1, miso;
    logic strict_miso=1'bz;
    logic [31:0] vcc=0;
    tri1 hold_pin, wp_pin;
    bit enabled=0, pending=0, ready_half=0;
    logic [31:0] pending_addr, ready_data;
    integer accepted=0, completed=0, aborted=0, resets=0, wait_cycles=0;
    integer headers=0, serial_edges=0, serial_words=0, request_word_count=0;
    integer max_wait=0, sck_edges=0;
    logic [31:0] header=0;
    logic [6:0] states_seen=0, reset_states=0;
    logic [1:0] reset_sck_levels=0;
    realtime rise_at=-1e6, fall_at=-1e6, cs_up_at=-1e6;
    realtime cs_down_at=-1e6, mosi_at=-1e6;
    assign #(FAULT==3 ? 3.5 : 0.0) dq0=mosi^(FAULT==1);
    assign #(FAULT==2 ? 12.0 : 0.0) miso=strict_miso;
    assign pready=FAULT==5 ? (psel && penable) : dut_ready;

    always @(negedge sck) if(!cs[0]) begin
        #1.0;
        if(!cs[0]) strict_miso=1'bx;
        #((tclqv_ps-1000)/1000.0);
        strict_miso=cs[0] ? 1'bz : dq1;
    end
    always @(posedge cs[0]) strict_miso=1'bz;

`ifdef GATE_NETLIST
    spi_flash dut(
`else
    spi_flash #(.flash_addr_end(32'h40ffffff)) dut(
`endif
        .pclk, .presetn, .paddr, .psel, .penable, .pwrite, .pwdata, .pwstrb,
        .pready(dut_ready), .prdata, .pslverr, .spi_clk(sck), .spi_cs(cs),
        .spi_mosi(mosi), .spi_miso(miso), .spi_irq_out(irq));
    N25Qxxx #(.memory_file("data.vmf")) flash(
        .S(cs[0]), .C_(sck), .HOLD_DQ3(hold_pin), .DQ0(dq0), .DQ1(dq1),
        .Vcc(vcc), .Vpp_W_DQ2(wp_pin));
`ifdef SDF_TEST
    string sdf_path;
    integer delayed_sck_edges=0;
    realtime pclk_changed_at=0;
    always @(pclk) pclk_changed_at=$realtime;
    always @(sck) if(enabled && $realtime-pclk_changed_at>0.005) delayed_sck_edges++;
    initial begin
        if(!$value$plusargs("sdf=%s",sdf_path)) $fatal(1,"SDF path required");
        $sdf_annotate(sdf_path,dut);
    end
`endif

    initial begin
        if($value$plusargs("half_ps=%d",half_ps)) begin end
        forever #(half_ps/1000.0) pclk=~pclk;
    end
    initial begin
        #1000000000;
        $fatal(1,"ACCEPT_TIMEOUT global");
    end

    // These monitors are intentionally NOT disabled while presetn is low.
    always @(posedge sck) if(enabled) begin
        if(cs[0]!==0) $fatal(1,"PIN_CLOCK unselected SCK rise");
        if($realtime-fall_at < 4.0-0.0005) $fatal(1,"PIN_TCL short SCK low");
        if($realtime-rise_at < 1000.0/108.0-0.0005) $fatal(1,"PIN_FREQ SCK >108MHz");
        if($realtime-cs_down_at < 4.0-0.0005) $fatal(1,"PIN_CSS short CS setup");
        if($realtime-mosi_at < 2.0-0.0005) $fatal(1,"PIN_MOSI_SETUP");
        rise_at=$realtime;
        sck_edges++;
        if(serial_edges<32) header={header[30:0],dq0};
        serial_edges++;
        if(serial_edges>=72 && (serial_edges-40)%32==0) serial_words++;
        if(serial_edges==32) begin
            if(header[31:24]!==8'h0b) $fatal(1,"PIN_OPCODE got %h",header);
            if(presetn && pending && header[23:0]!==pending_addr[23:0])
                $fatal(1,"PIN_ADDRESS got %h expected %h",header,pending_addr);
            headers++;
        end
    end
    always @(negedge sck) if(enabled) begin
        if($realtime-rise_at < 4.0-0.0005) $fatal(1,"PIN_TCH short SCK high");
        fall_at=$realtime;
        sck_edges++;
    end
    always @(negedge cs[0]) if(enabled) begin
        if(sck!==0) $fatal(1,"PIN_MODE CS asserted with SCK high");
        if($realtime-cs_up_at < 20.0-0.0005) $fatal(1,"PIN_CSHIGH short CS interval");
        cs_down_at=$realtime;
        serial_edges=0;
        header=0;
    end
    always @(posedge cs[0]) if(enabled) begin
        if($realtime-rise_at < 4.0-0.0005) $fatal(1,"PIN_CSH short CS hold");
        cs_up_at=$realtime;
    end
    always @(dq0) if(enabled) begin
        if(!cs[0] && $realtime-rise_at < 3.0-0.0005) $fatal(1,"PIN_MOSI_HOLD");
        mosi_at=$realtime;
    end

    function automatic [7:0] byte_at(input logic [23:0] a);
        logic [31:0] x;
        case(a[10:8])
            0: byte_at=8'h00;
            1: byte_at=8'hff;
            2: byte_at=8'h55;
            3: byte_at=8'haa;
            4: byte_at=8'b1<<a[2:0];
            5: byte_at=~(8'b1<<a[2:0]);
            default: begin
                x=a*32'h9e3779b1+32'h7f4a7c15; x=x^(x>>16);
                byte_at=x[7:0]^x[15:8]^x[31:24];
            end
        endcase
    endfunction
    function automatic [31:0] word_at(input logic [23:0] a);
        for(int b=0;b<4;b++) word_at[b*8+:8]=byte_at(a+24'(b));
    endfunction
    function automatic [31:0] random_next(input logic [31:0] x);
        x=x^(x<<13); x=x^(x>>17); x=x^(x<<5); return x;
    endfunction

    // APB legal-master checks and an address-based, independent data oracle.
    always @(posedge pclk) if(enabled && presetn) begin
        if(cs[1]!==1 || irq!==0 || pslverr!==0) $fatal(1,"APB unexpected outputs");
        if(psel && !penable) begin
            if(pending) $fatal(1,"APB_SETUP duplicate pending transaction");
            pending=1; pending_addr=paddr; accepted++; wait_cycles=0;
            request_word_count=serial_words;
        end else if(psel && penable) begin
            if(!pending || paddr!==pending_addr || pwrite!==0)
                $fatal(1,"APB_MASTER changed request or missing SETUP");
            wait_cycles++;
            if(wait_cycles>250) $fatal(1,"APB_LIVENESS timeout");
            if(pready===1) begin
                if(serial_words!=request_word_count+1)
                    $fatal(1,"APB_SERIAL_COUNT response without exactly 32 new data clocks");
                if(prdata!==word_at(pending_addr[23:0]))
                    $fatal(1,"APB_DATA addr=%h got=%h expected=%h",pending_addr,prdata,word_at(pending_addr[23:0]));
                if(ready_half && prdata!==ready_data) $fatal(1,"APB_DATA unstable at completion");
                pending=0; completed++;
                if(wait_cycles>max_wait) max_wait=wait_cycles;
            end else if(pready!==0) $fatal(1,"APB_READY unknown");
        end else if(penable || pending) $fatal(1,"APB_MASTER abandoned access");
    end
    always @(negedge pclk) begin
        ready_half=presetn && psel && penable && pready;
        ready_data=prdata;
    end
    always @(negedge presetn) begin
        if(enabled) begin
            if(pending) aborted++;
            pending=0; ready_half=0;
            reset_sck_levels[sck]=1;
            #(4.0*half_ps/1000.0+0.005);
            if(cs!==2'b11 || sck!==0 || pready!==0)
                $fatal(1,"RESET_QUIESCE not idle within two PCLK cycles");
        end
    end
    generate if(!GATE) begin
        always @(posedge pclk) if(enabled && presetn && !$isunknown(dut.state))
            states_seen[dut.state]=1;
        always @(negedge presetn) if(enabled && !$isunknown(dut.state))
            reset_states[dut.state]=1;
    end endgenerate

    task automatic setup_read(input logic [23:0] addr,input int idle=0);
        @(negedge pclk); #0.002; psel=0; penable=0;
        repeat(idle) @(negedge pclk);
        #0.002; psel=1; paddr={8'h40,addr};
        @(negedge pclk); #0.002; penable=1;
        if(FAULT==4) paddr=paddr^32'h4;
    endtask
    task automatic read_word(input logic [23:0] addr,input int idle=0);
        setup_read(addr,idle);
        do @(posedge pclk); while(pready!==1);
        #0.002;
    endtask
    task automatic idle_bus(input int cycles);
        integer edges_before;
        @(negedge pclk); #0.002; psel=0; penable=0;
        repeat(3) @(negedge pclk);
        edges_before=sck_edges;
        repeat(cycles) @(negedge pclk);
        if(sck_edges!=edges_before || pready!==0) $fatal(1,"IDLE_EXTRA transaction/clock");
    endtask
    task automatic reset_case(input int offset,input int ph,input int width);
        realtime delta, pulse;
        bit done;
        setup_read(24'h006600+24'(offset*4));
        done=0;
        repeat(offset) begin
            @(posedge pclk); if(pready===1) done=1;
            @(negedge pclk); #0.002;
            if(done) begin psel=0; penable=0; end
        end
        case(ph)
            0: delta=0.001;
            1: delta=half_ps/1000.0-0.003;
            2: delta=half_ps/1000.0+0.001;
            3: delta=2.0*half_ps/1000.0-0.003;
            default: delta=(ph-3)*0.4*half_ps/1000.0;
        endcase
        case(width)
            0: pulse=0.4*half_ps/1000.0;
            1: pulse=2.0*half_ps/1000.0;
            2: pulse=4.0*half_ps/1000.0+0.003;
            default: pulse=200.0;
        endcase
        #(delta);
        $display("RESET_CASE offset=%0d phase=%0d width=%0d sck=%b time=%0.3f",offset,ph,width,sck,$realtime);
        presetn=0; psel=0; penable=0;
        #(pulse); presetn=1; resets++;
        // First legal request immediately after release; no testbench guard time.
        read_word(24'h00c680+24'(offset*4));
        read_word(24'h00c684+24'(offset*4));
    endtask

    initial begin
        if($value$plusargs("tclqv_ps=%d",tclqv_ps)) begin end
        if(tclqv_ps<1000) $fatal(1,"invalid tCLQV");
        if($value$plusargs("seed=%d",seed)) begin end
        if($value$plusargs("random_reads=%d",random_reads)) begin end
        if($value$plusargs("reset_offsets=%d",reset_offsets)) begin end
        if($value$plusargs("phase_count=%d",phase_count)) begin end
        if($value$plusargs("width_count=%d",width_count)) begin end
        if($value$plusargs("scenario=%d",scenario)) begin end
        #50; vcc=3300;
        #2000;
        @(negedge pclk); #0.002; enabled=1; presetn=1;
        // Full deterministic data pattern/page/4K sweep, and no-idle APB traffic.
        for(int i=0;i<(scenario==0 ? 1100 : 8);i++) read_word(24'(i*4));
        if(scenario==0) begin
            for(int i=0;i<random_reads;i++) begin
                seed=random_next(seed); read_word(24'(seed)&24'hfffffc,i%31);
            end
            read_word(24'hfffff8); read_word(24'hfffffc); read_word(0); read_word(4);
            read_word(4,100); read_word(0); read_word(24'h7ffffc); read_word(24'h800000);
            read_word(24'h000ffc); read_word(24'h001000);
            idle_bus(4096); read_word(24'h001004);
        end else begin
            for(int off=0;off<reset_offsets;off++)
                for(int ph=0;ph<phase_count;ph++)
                    for(int w=0;w<width_count;w++) reset_case(off,ph,w);
        end
        idle_bus(64);
        if(accepted!=completed+aborted || pending) $fatal(1,"APB_ACCOUNTING lost/extra response");
`ifdef SDF_TEST
        if(delayed_sck_edges<100) $fatal(1,"SDF_INACTIVE no measured clock-to-pin delay");
        $display("SDF_ACTIVE delayed_sck_edges=%0d",delayed_sck_edges);
`endif
        if(scenario==1 && reset_offsets>=164 && phase_count>=4 && !GATE && reset_states!==7'h7f)
            $fatal(1,"RESET_COVERAGE states=%h",reset_states);
        if(scenario==1 && reset_offsets>=164 && phase_count>=4 && reset_sck_levels!==2'b11)
            $fatal(1,"RESET_COVERAGE missing SCK polarity");
        $display("ACCEPT_PASS accepted=%0d completed=%0d aborted=%0d resets=%0d max_wait=%0d states=%h reset_states=%h reset_sck=%b headers=%0d",
                 accepted,completed,aborted,resets,max_wait,states_seen,reset_states,reset_sck_levels,headers);
        $finish;
    end
endmodule
