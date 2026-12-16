module uart_tb #(parameter GATE=0, parameter FAULT=0);
    timeunit 1ns;timeprecision 1ps;
    integer half_ps=5000;
    reg clk=0,resetn=0,sel=0,en=0,wr=0,rx=1;
    reg [31:0] addr=0,wdata=0;
    reg [3:0] strb=15,modem=4'b1111;
    wire ready,error,tx_raw,irq,rts,dtr;
    wire tx=FAULT==1 ? ~tx_raw : tx_raw;
    wire [31:0] rdata;
    wire rx_pin=FAULT==2 ? ~rx : rx;
`ifdef GATE_NETLIST
    uart_ip dut(
`else
    uart_ip #(.EXTERNAL_MODEM(1)) dut(
`endif
        .clk,.resetn,.in_psel(sel),.in_penable(en),.in_pprot(3'b0),
        .in_paddr(addr),.in_pwrite(wr),.in_pwdata(wdata),.in_pstrb(strb),
        .in_pready(ready),.in_pslverr(error),.in_prdata(rdata),
        .uart_rx(rx_pin),.uart_tx(tx_raw),.modem_inputs(modem),.irq,.rts,.dtr);
    initial begin
        if($value$plusargs("half_ps=%d",half_ps))begin end
        forever #(half_ps/1000.0)clk=~clk;
    end
    integer apbs=0,tx_frames=0,rx_frames=0,errors_checked=0,resets=0,formats=0;
    integer tail=0,head=0;
    reg[7:0] expect_data[0:8191],expect_lcr[0:8191];
    integer expect_div[0:8191];
    reg check_tx=0,tx_decoding=0;
    realtime last_start=-1e9,last_frame_duration=0;
    function automatic bit parity(input reg[7:0] d,input reg[7:0] l);
        bit p;
        p=0;for(int i=0;i<5+int'(l[1:0]);i++)p^=d[i];
        return l[5] ? !l[4] : l[4] ? p : !p;
    endfunction
    function automatic realtime bit_time(input integer div);
        return 32.0*half_ps*div/1000.0;
    endfunction
    function automatic realtime stop_bits(input reg[7:0] l);
        return !l[2] ? 1.0 : l[1:0]==0 ? 1.5 : 2.0;
    endfunction
    task automatic sample_tx(input bit want,input string field);
        if(tx!==want)$fatal(1,"TX_MODEL field=%s frame=%0d got=%b want=%b time=%0.3f",field,head,tx,want,$realtime);
    endtask
    initial forever begin
        reg[7:0] d,l;
        realtime bt,start_time;
        @(negedge tx);
        if(check_tx && resetn)begin
            if(head>=tail)$fatal(1,"TX_UNEXPECTED_FRAME");
            d=expect_data[head];l=expect_lcr[head];bt=bit_time(expect_div[head])*(FAULT==3?0.8:1.0);start_time=$realtime;
            if(start_time+0.002<last_start+last_frame_duration)$fatal(1,"TX_STOP_SHORT");
            last_start=start_time;last_frame_duration=(1+5+int'(l[1:0])+int'(l[3])+stop_bits(l))*bt;
            tx_decoding=1;
            #(bt/2);sample_tx(0,"start");
            for(int b=0;b<5+int'(l[1:0]);b++)begin #(bt);sample_tx(d[b],"data");end
            if(l[3])begin #(bt);sample_tx(parity(d,l),"parity");end
            #(bt);sample_tx(1,"stop");
            if(l[2])begin #(bt*(stop_bits(l)-0.6));sample_tx(1,"extra_stop");end
            head++;tx_frames++;tx_decoding=0;
        end
    end
    task automatic tick(input integer n);repeat(n)@(posedge clk);#0.002;endtask
    task automatic apb(input integer offset,input bit write,input reg[7:0] data,output reg[7:0] result);
        @(negedge clk);#0.002;addr=32'(offset);wr=write;
`ifdef ENDIAN_BIG
        wdata=32'(data)<<(8*(3-offset%4));
`else
        wdata=32'(data)<<(8*(offset%4));
`endif
        sel=1;en=0;
        @(negedge clk);#0.002;en=1;
        @(posedge clk);
        if(ready!==1 || error!==0)$fatal(1,"APB_HANDSHAKE");
        if(!write && (rdata[31:24]!==rdata[7:0] || rdata[23:16]!==rdata[7:0] || rdata[15:8]!==rdata[7:0]))$fatal(1,"READ_LANES");
        result=rdata[7:0];apbs++;
        @(negedge clk);#0.002;sel=0;en=0;wr=0;
    endtask
    task automatic write_reg(input integer off,input reg[7:0] data);reg[7:0] ignored;apb(off,1,data,ignored);endtask
    task automatic read_check(input integer off,input reg[7:0] mask,want);reg[7:0] got;apb(off,0,0,got);if((got&mask)!==want)$fatal(1,"CSR off=%0d got=%h mask=%h want=%h",off,got,mask,want);endtask
    task automatic reset_uart;
        check_tx=0;rx=1;sel=0;en=0;wr=0;resetn=0;
        tick(5);@(negedge clk);#0.123;resetn=1;tick(5);
        if(tx_raw!==1 || irq!==0)$fatal(1,"RESET_OUTPUTS");
        tail=0;head=0;last_start=-1e9;last_frame_duration=0;resets++;
    endtask
    task automatic configure(input reg[7:0] l,input integer div);
        write_reg(3,l|8'h80);write_reg(1,8'(div>>8));write_reg(0,8'(div));
        read_check(0,255,8'(div));read_check(1,255,8'(div>>8));
        write_reg(3,l);write_reg(2,8'h07);tick(6);
    endtask
    task automatic expect_tx(input reg[7:0] d,l,input integer div);
        expect_data[tail]=d;expect_lcr[tail]=l;expect_div[tail]=div;tail++;check_tx=1;
    endtask
    task automatic wait_tx;
        integer n;reg[7:0] status;
        n=0;while(head<tail || tx_decoding)begin tick(16);if(++n>200000)$fatal(1,"TX_TIMEOUT head=%0d tail=%0d",head,tail);end
        n=0;do begin apb(5,0,0,status);if(++n>200000)$fatal(1,"TEMT_TIMEOUT");end while(!status[6]);
        if(status[5:0]!==6'b100000)$fatal(1,"TX_FINAL_STATUS %h",status);
    endtask
    task automatic send_rx(input reg[7:0] d,l,input integer div,input bit pe,fe,input realtime skew);
        realtime bt;
        bt=bit_time(div)*skew;
        #0.137;rx=0;#(bt);
        for(int b=0;b<5+int'(l[1:0]);b++)begin rx=d[b];#(bt);end
        if(l[3])begin rx=parity(d,l)^pe;#(bt);end
        rx=!fe;#(bt*stop_bits(l));rx=1;#(bt*0.25);
    endtask
    task automatic check_rx(input reg[7:0] want,input reg[7:0] status_mask,status_value);
        integer n;reg[7:0] status,got;
        n=0;do begin apb(5,0,0,status);if(++n>10000)$fatal(1,"RX_TIMEOUT");end while(!status[0]);
        if((status&status_mask)!==status_value)$fatal(1,"RX_STATUS got=%h mask=%h want=%h",status,status_mask,status_value);
        apb(0,0,0,got);if(got!==want)$fatal(1,"RX_DATA got=%h want=%h",got,want);
        tick(4);rx_frames++;
    endtask
    task automatic back_to_back;
        reg[7:0] pattern[0:7];
        reset_uart();configure(3,3);
        for(int i=0;i<8;i++)begin pattern[i]=8'(8'h91+i*17);expect_tx(pattern[i],3,3);end
        @(negedge clk);#0.002;sel=1;en=0;wr=1;addr=0;
`ifdef ENDIAN_BIG
        wdata=32'(pattern[0])<<24;
`else
        wdata=pattern[0];
`endif
        for(int i=0;i<8;i++)begin
            @(negedge clk);#0.002;en=1;
            @(posedge clk);if(ready!==1)$fatal(1,"BACK_TO_BACK_READY");apbs++;
            @(negedge clk);#0.002;en=0;
            if(i<7)begin
`ifdef ENDIAN_BIG
                wdata=32'(pattern[i+1])<<24;
`else
                wdata=pattern[i+1];
`endif
            end else begin sel=0;wr=0;end
        end
        wait_tx();$display("BACK_TO_BACK_PASS");
    endtask
    task automatic overflow_receive;
        reset_uart();configure(3,1);write_reg(1,4);
        for(int i=0;i<17;i++)send_rx(8'(i+8'h40),3,1,0,0,1);
        tick(12);read_check(2,15,6);read_check(5,8'h83,8'h83);errors_checked++;
        // Full FIFO must retain its oldest queued bytes and discard overflow.
        for(int i=0;i<16;i++)check_rx(8'(i+8'h40),8'h1f,1);
        tick(12);read_check(5,1,0);
        $display("RX_OVERFLOW_PASS");
    endtask
    initial begin
        reg[7:0] l,d,v,status;
        integer div;
        if($test$plusargs("back_to_back_only"))begin back_to_back();$display("UART_FOCUS_PASS");$finish;end
        if($test$plusargs("overflow_only"))begin overflow_receive();$display("UART_FOCUS_PASS");$finish;end
        reset_uart();read_check(3,255,3);read_check(5,255,8'h60);read_check(2,255,8'hc1);
        for(int i=0;i<256;i++)begin write_reg(7,8'(i));read_check(7,255,8'(i));end
        strb=0;write_reg(7,8'hbd);read_check(7,255,8'hbd);strb=15;
        write_reg(32'h1007,8'h69);read_check(7,255,8'h69);read_check(4,255,0);
        for(int n=0;n<4;n++)for(int par=0;par<5;par++)for(int stop=0;stop<2;stop++)begin
            reset_uart();l=8'(n|(stop<<2)|(par==0?0:par==1?8:par==2?24:par==3?40:56));
            div=1+(n+par+stop)%3;configure(l,div);
            for(int j=0;j<3;j++)begin
                d=8'((8'h35+j*8'h57) & ((1<<(5+n))-1));
                expect_tx(d,l,div);write_reg(0,d);
                send_rx(d,l,div,0,0,1.0);check_rx(d,8'h1f,1);
            end
            wait_tx();formats++;
        end
        back_to_back();
        overflow_receive();
        // Independent asynchronous RX with +/-2% baud mismatch.
        reset_uart();configure(3,3);
        for(int i=0;i<64;i++)begin
            d=8'($urandom);send_rx(d,3,3,0,0,i%2?0.98:1.02);check_rx(d,8'h1f,1);
        end
        reset_uart();configure(3,1);
        for(int i=0;i<256;i++)begin
            d=8'(i);expect_tx(d,3,1);write_reg(0,d);
            send_rx(d,3,1,0,0,1);check_rx(d,8'h1f,1);
        end
        wait_tx();
        // All 16 FIFO positions, wraparound, and receiver trigger levels.
        for(int level=0;level<4;level++)begin
            reset_uart();configure(3,1);write_reg(2,8'((level<<6)|7));write_reg(1,1);
            for(int i=0;i<16;i++)begin
                send_rx(8'(i^8'ha6),3,1,0,0,1);tick(12);
                if(i+1<(level==0?1:level==1?4:level==2?8:14))read_check(2,15,1);
                else read_check(2,15,4);
            end
            if(irq!==1)$fatal(1,"RDA_IRQ_MISSING");
            for(int i=0;i<16;i++)check_rx(8'(i^8'ha6),8'h1f,1);
            tick(12);read_check(5,1,0);read_check(2,15,1);
            for(int i=0;i<4;i++)begin send_rx(8'(i+9),3,1,0,0,1);check_rx(8'(i+9),8'h1f,1);end
        end
        // RX timeout below trigger level; read clears pending timeout.
        reset_uart();configure(3,1);write_reg(2,8'hc7);write_reg(1,1);
        send_rx(8'h9c,3,1,0,0,1);tick(700);read_check(2,15,12);
        if(irq!==1)$fatal(1,"TIMEOUT_IRQ");check_rx(8'h9c,8'h1f,1);tick(12);read_check(2,15,1);
        // Parity/framing errors, status IRQ, clear-on-read and recovery.
        reset_uart();configure(8'h1b,2);write_reg(1,4);
        send_rx(8'h5a,8'h1b,2,1,0,1);tick(12);read_check(2,15,6);check_rx(8'h5a,8'h1f,5);errors_checked++;
        tick(12);read_check(5,8'h1e,0);read_check(2,15,1);
        send_rx(8'hc3,8'h1b,2,0,1,1);tick(12);check_rx(8'hc3,8'h1f,9);errors_checked++;
        // Sweep the three APB polling phases across the first readable byte.
        for(int phase=0;phase<3;phase++)begin
            configure(3,1);
            fork
                send_rx(8'h45,3,1,0,1,1);
                begin tick(phase+1);check_rx(8'h45,8'h9f,8'h89);end
            join
            read_check(5,8'h9f,0);
        end
        // Equal adjacent errors must each be reported exactly once.
        send_rx(8'h45,3,1,0,1,1);send_rx(8'h43,3,1,0,1,1);
        read_check(5,8'h9f,8'h89);read_check(5,8'h9f,1);read_check(0,255,8'h45);
        check_rx(8'h43,8'h9f,8'h89);read_check(5,8'h9f,0);
        $display("RX_STATUS_PHASE_PASS");
        // Break receive, sustained low only one FIFO entry, then recovery.
        reset_uart();configure(3,1);rx=0;#(bit_time(1)*24);rx=1;tick(12);
        check_rx(0,8'h11,8'h11);tick(12);read_check(5,1,0);errors_checked++;
        send_rx(8'hd5,3,1,0,0,1);check_rx(8'hd5,8'h1f,1);
        // False start shorter than the half-bit qualification must be ignored.
        reset_uart();configure(3,2);#1.137;rx=0;#(bit_time(2)*0.2);rx=1;tick(400);read_check(5,1,0);
        // TX break is asynchronous to the serial state machine.
        write_reg(3,8'h43);tick(4);if(tx_raw!==0)$fatal(1,"TX_BREAK");write_reg(3,3);tick(4);if(tx_raw!==1)$fatal(1,"TX_BREAK_RELEASE");
        // Internal data loopback keeps the external TX pin high.
        reset_uart();configure(3,2);write_reg(4,8'h10);write_reg(0,8'hb6);tick(400);
        if(tx_raw!==1)$fatal(1,"LOOPBACK_EXTERNAL_TX");check_rx(8'hb6,8'h1f,1);
        // Modem outputs and status interrupt (actual old-IP input conventions).
        reset_uart();write_reg(4,3);tick(4);if(rts!==1 || dtr!==1)$fatal(1,"MODEM_OUTPUTS");
        apb(6,0,0,v);tick(4);write_reg(1,8);modem=0;tick(12);read_check(2,15,0);
        apb(6,0,0,v);if(v[3:0]!==15)$fatal(1,"MODEM_DELTA %h",v);tick(12);read_check(2,15,1);
        // THRE acknowledge and interrupt priority: line status > RX > timeout > TX > modem.
        reset_uart();configure(8'h1b,1);write_reg(1,15);tick(12);
        apb(6,0,0,v);tick(12);read_check(2,15,2);tick(12);read_check(2,15,1);
        expect_tx(8'h6d,8'h1b,1);write_reg(0,8'h6d);wait_tx();tick(12);
        send_rx(8'h7a,8'h1b,1,1,0,1);tick(12);read_check(2,15,6);
        read_check(5,8'h05,5);tick(12);read_check(2,15,4);
        apb(0,0,0,v);if(v!==8'h7a)$fatal(1,"IRQ_PRIORITY_DATA");tick(12);read_check(2,15,2);
        tick(12);write_reg(1,0);read_check(2,15,1);if(irq!==0)$fatal(1,"IER_MASK");
        // FIFO reset flushes queued data; no FIFO-disable capability is assumed.
        reset_uart();configure(3,0);
        for(int i=0;i<16;i++)write_reg(0,8'(i));
        write_reg(2,4);tick(6);configure(3,1);tick(500);if(tx_raw!==1)$fatal(1,"TX_FIFO_RESET");
        for(int i=0;i<6;i++)send_rx(8'(i),3,1,0,0,1);
        write_reg(2,2);tick(8);read_check(5,1,0);
        send_rx(8'h68,3,1,0,0,1);check_rx(8'h68,8'h1f,1);
        // Small and high-byte divisors, TX timing checked by independent pins.
        for(int i=0;i<4;i++)begin
            div=i==0?1:i==1?7:i==2?54:257;reset_uart();configure(3,div);
            expect_tx(8'ha5,3,div);write_reg(0,8'ha5);wait_tx();
        end
        // Divider zero disables progress until DLL restarts it.
        reset_uart();configure(3,0);write_reg(0,8'ha9);tick(2000);if(tx_raw!==1)$fatal(1,"DIV_ZERO");
        expect_tx(8'ha9,3,2);write_reg(3,8'h83);write_reg(0,2);write_reg(3,3);wait_tx();
        // Reset in flight at differing frame offsets; discard aborted frame.
        for(int i=0;i<20;i++)begin
            reset_uart();configure(3,1);write_reg(0,8'h5a);tick(7*i+1);
            #0.137;resetn=0;#0.357;resetn=1;tick(6);resets++;
            if(tx_raw!==1)$fatal(1,"RESET_IN_FLIGHT");
            configure(3,1);expect_tx(8'hc7,3,1);write_reg(0,8'hc7);wait_tx();
        end
        for(int i=0;i<20;i++)begin
            reset_uart();configure(3,1);rx=0;tick(3*i+1);
            #0.137;resetn=0;rx=1;#0.357;resetn=1;tick(6);resets++;
            configure(3,1);send_rx(8'hd3,3,1,0,0,1);check_rx(8'hd3,8'h1f,1);
        end
        $display("UART_PASS apb=%0d tx=%0d rx=%0d formats=%0d error_cases=%0d resets=%0d gate=%0d",apbs,tx_frames,rx_frames,formats,errors_checked,resets,GATE);$finish;
    end
    initial begin #100000000;$fatal(1,"GLOBAL_TIMEOUT");end
endmodule
