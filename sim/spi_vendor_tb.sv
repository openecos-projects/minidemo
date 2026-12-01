module spi_vendor_tb #(
    parameter integer GATE=0,
    parameter integer FAULT=0
);
    timeunit 1ns;
    timeprecision 1ps;
    integer half_ps=2315, random_reads=512, reset_tests=146, seed=32'h13579bdf;
    logic pclk=0, presetn=0, psel=0, penable=0, pwrite=0;
    logic [31:0] paddr=0, pwdata=0;
    logic [3:0] pwstrb=0;
    wire pready, pslverr, irq, sck, mosi;
    wire [31:0] prdata;
    wire [1:0] cs;
    wire dq0, dq1, miso_at_dut;
    logic strict_miso=1'bz;
    realtime last_rise=-1000.0;
    tri1 hold_pin, wp_pin;
    logic [31:0] vcc=0;
    int reads=0, resets=0;
    logic [7:0] states_seen=0;
    assign #(FAULT==3 ? 3.5 : 0.0) dq0=mosi^(FAULT==1);
    // The ECOS vendor copy halves Fast Read tCLQV and suppresses output X.
    // Keep its protocol/data model untouched, but make the external timing
    // contract strict: old data until 1 ns, unknown until 5 ns, then valid.
    always @(negedge sck) if(!cs[0]) begin
        #1.0;
        if(!cs[0]) strict_miso=1'bx;
        #4.0;
        strict_miso=cs[0] ? 1'bz : dq1;
    end
    always @(posedge cs[0]) strict_miso=1'bz;
    // The model's integer TC=9 ns permits 111 MHz despite fC=108 MHz.
    always @(posedge sck) if(!cs[0]) begin
        if($realtime-last_rise < 1000.0/108.0-0.0005)
            $fatal(1,"STRICT_TIMING SCK exceeds 108 MHz");
        last_rise=$realtime;
    end
    assign #(FAULT==2 ? 3.0 : 0.0) miso_at_dut=strict_miso;
`ifdef GATE_NETLIST
    spi_flash dut(
`else
    spi_flash #(.flash_addr_end(32'h40ffffff)) dut(
`endif
        .pclk, .presetn, .paddr, .psel, .penable, .pwrite, .pwdata, .pwstrb,
        .pready, .prdata, .pslverr, .spi_clk(sck), .spi_cs(cs),
        .spi_mosi(mosi), .spi_miso(miso_at_dut), .spi_irq_out(irq));
    N25Qxxx #(.memory_file("data.vmf")) flash(
        .S(cs[0]), .C_(sck), .HOLD_DQ3(hold_pin), .DQ0(dq0), .DQ1(dq1),
        .Vcc(vcc), .Vpp_W_DQ2(wp_pin));

    initial begin
        if ($value$plusargs("half_ps=%d",half_ps)) begin end
        forever #(half_ps/1000.0) pclk=~pclk;
    end
    initial begin
        #100000000;
        $fatal(1,"global timeout");
    end
    always @(posedge pclk) if(presetn) begin
        if (cs[1] !== 1'b1) $fatal(1,"unselected CS asserted");
        if (irq !== 0 || pslverr !== 0) $fatal(1,"unexpected error/IRQ");
    end
    generate if(!GATE) begin
      always @(posedge pclk) if(presetn) begin
        states_seen[dut.state] <= 1'b1;
        if ((dut.state==3 || dut.state==4 || dut.state==5) && dut.phase !== sck)
            $fatal(1,"phase/clock invariant (STA enable assumption) violated");
      end
    end endgenerate

    function automatic [7:0] expected_byte(input logic [23:0] a);
        logic [31:0] x;
        case(a[10:8])
            0: expected_byte=8'h00;
            1: expected_byte=8'hff;
            2: expected_byte=8'h55;
            3: expected_byte=8'haa;
            4: expected_byte=8'b1 << a[2:0];
            5: expected_byte=~(8'b1 << a[2:0]);
            default: begin
                x=a*32'h9e3779b1+32'h7f4a7c15;
                x=x^(x>>16);
                expected_byte=x[7:0]^x[15:8]^x[31:24];
            end
        endcase
    endfunction
    function automatic [31:0] expected_word(input logic [23:0] a);
        for(int b=0;b<4;b++) expected_word[b*8+:8]=expected_byte(a+24'(b));
    endfunction
    function automatic [31:0] next_random(input logic [31:0] x);
        x=x^(x<<13); x=x^(x>>17); x=x^(x<<5);
        return x;
    endfunction

    task automatic setup_request(input logic[23:0] addr,input int idle=0);
        @(negedge pclk); #0.001;
        psel=0; penable=0;
        repeat(idle) @(negedge pclk);
        #0.001; psel=1; paddr={8'h40,addr};
        @(negedge pclk); #0.001; penable=1;
    endtask
    task automatic read_word(input logic[23:0] addr,input int idle=0);
        int waited;
        setup_request(addr,idle);
        waited=0;
        do begin
            @(posedge pclk);
            if (++waited>250) $fatal(1,"APB timeout at %h",addr);
        end while(pready!==1'b1);
        if(prdata!==expected_word(addr))
            $fatal(1,"data mismatch addr=%h got=%h expected=%h",addr,prdata,expected_word(addr));
        reads++;
        // Change signals at a falling edge in setup_request, not this edge.
    endtask
    task automatic reset_during_read(input int offset);
        setup_request(24'h006600+(offset*4));
        repeat(offset) begin
            @(posedge pclk);
            if(pready) begin #0.001; psel=0; penable=0; end
        end
        if(sck===1'b1) @(negedge sck);
        #1;
        $display("RESET_BEGIN offset=%0d",offset);
        presetn=0; psel=0; penable=0;
        #200;
        if(cs!==2'b11 || sck!==0 || pready!==0) $fatal(1,"reset outputs incorrect");
        @(negedge pclk); #0.001; presetn=1;
        $display("RESET_END");
        resets++;
        read_word(24'h00c680+24'(offset*4));
    endtask

    initial begin
        if($value$plusargs("random_reads=%d",random_reads)) begin end
        if($value$plusargs("reset_tests=%d",reset_tests)) begin end
        if($value$plusargs("seed=%d",seed)) begin end
        #50; vcc=3300;
        #2000; // Exceeds this supplied model's read/full power-up delays.
        @(negedge pclk); #0.001; presetn=1;
        // Long stream crosses byte/page/4K boundaries and all data patterns.
        for(int i=0;i<1100;i++) read_word(24'(i*4));
        for(int i=0;i<random_reads;i++) begin
            seed=next_random(seed);
            read_word(24'(seed)&24'hfffffc,i%23);
        end
        // Repeats, backwards jumps, 24-bit wrap, distant addresses, idle gaps.
        read_word(24'hfffff8); read_word(24'hfffffc); read_word(0); read_word(4);
        read_word(4,100); read_word(0); read_word(24'h7ffffc); read_word(24'h800000);
        read_word(24'h000ffc); read_word(24'h001000);
        for(int i=0;i<reset_tests;i++) reset_during_read(i);
        @(negedge pclk); #0.001; psel=0; penable=0;
        repeat(100) @(posedge pclk);
        if(!GATE && states_seen[6:0]!==7'h7f) $fatal(1,"state coverage incomplete: %h",states_seen);
        $display("VENDOR_PASS reads=%0d resets=%0d states=%h half_ps=%0d seed=%0d",
                  reads,resets,states_seen,half_ps,seed);
        $finish;
    end
endmodule
