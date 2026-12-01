module ip_tb #(parameter VENDOR=0, parameter FAULT=0, parameter GATE=0, parameter logic [31:0] MAP_BASE=32'h30000000,
               parameter logic [31:0] REGS_BASE=32'h10000000, parameter integer NCS=2, parameter logic [31:0] MAP_BYTES=32'h02000000);
    timeunit 1ns; timeprecision 1ps;
    logic clk=0, resetn=0, clock_enable=1;
    integer half_ps=5000;
    initial if($test$plusargs("trace"))begin $dumpfile("ip/spi_flash/build/ip.vcd");$dumpvars(0,ip_tb);end
    initial begin
        if($value$plusargs("half_ps=%d",half_ps)) begin end
        forever begin wait(clock_enable);#(half_ps/1000.0);if(clock_enable)clk=~clk;end
    end
    logic [31:0] addr=0,wdata=0;
    logic [3:0] strb=0;
    logic sel=0,en=0,wr=0;
    wire ready,error,sck,mosi,raw_mosi,irq;
    assign mosi=FAULT==2 ? ~raw_mosi : raw_mosi;
    wire [31:0] rdata;
    wire [NCS-1:0] cs;
    logic miso_generic=1,command_test=0, model_enabled=1;
    wire miso_vendor,miso;
    logic [31:0] vcc=0;
    tri1 wp,hold_pin;
    wire unused_dq;
    logic strict_miso=1'bz;
    assign miso=FAULT==1 ? ~miso_generic : VENDOR ? strict_miso : miso_generic;
`ifdef GATE_NETLIST
    spi_flash_ip dut(
`else
    spi_flash_ip #(.FLASH_BASE(MAP_BASE),.FLASH_BYTES(MAP_BYTES),.CSR_BASE(REGS_BASE),.CS_COUNT(NCS)) dut(
`endif
        .pclk(clk),.presetn(resetn),.paddr(addr),.pwdata(wdata),.pstrb(strb),
        .psel(sel),.penable(en),.pwrite(wr),.pready(ready),.pslverr(error),.prdata(rdata),
        .spi_sck(sck),.spi_mosi(raw_mosi),.spi_cs_n(cs),.spi_miso(miso),.irq);
`ifdef VENDOR_MODEL
    N25Qxxx #(.memory_file("data.vmf")) flash(.S(cs[0]),.C_(sck),.DQ0(mosi),.DQ1(miso_vendor),
       .HOLD_DQ3(hold_pin),.Vpp_W_DQ2(wp),.Vcc(vcc));
    always @(negedge sck) if(!cs[0]) begin
        #1; if(!cs[0])strict_miso=1'bx;
        #4; strict_miso=cs[0] ? 1'bz : miso_vendor;
    end
    always @(posedge cs[0]) strict_miso=1'bz;
`endif
    integer last_access_cycles=0;
    integer transactions=0,errors=0,commands=0,mapped_reads=0,reset_tests=0;
    logic [31:0] value;
    integer monitor_mode=0,monitor_map_mode=0,monitor_map_div=0,monitor_cmd_div=1;
    integer expected_bits=0,observed_bits=0,expected_mode=0;
    bit expected_lsb=0,expected_tx_negedge=1,expected_rx_negedge=0;
    logic [NCS-1:0] expected_map_mask='b1,expected_cmd_mask='b1;
    integer edge_count=0,header_bits=32,dummy_bits=8,data_bit=0,rx_serial_count=0;
    logic[39:0] header=0;
    logic[31:0] stream_address=0;
    logic[127:0] expected_tx,observed_tx,slave_tx;
    integer expected_chip=0;
    logic[7:0] expected_opcode=8'h0b;
    realtime last_edge=-1e6,cs_asserted=-1e6;
    bit first_edge=1;
    realtime last_up=-1e6,last_down=-1e6,last_cs_up=-1e6,last_mosi=-1e6;
    realtime vendor_last_rise=-1e6;
    bit monitor=0;
    wire selected=cs!={NCS{1'b1}};
    logic mosi_pre=0;
    always @(negedge clk) mosi_pre=raw_mosi;
    always @(posedge sck) if(monitor && selected) begin
        if(VENDOR) begin
            if($realtime-vendor_last_rise+0.001 <
               1000.0/(!command_test && expected_opcode==8'h03 ? 54.0 : 108.0))
                $fatal(1,"FLASH_MAX_FREQ");
            vendor_last_rise=$realtime;
        end
        if($realtime-last_down<4.0) $fatal(1,"PIN_TCL");
        last_up=$realtime;
    end
    always @(negedge sck) if(monitor && selected) begin
        if($realtime-last_up<4.0) $fatal(1,"PIN_TCH");
        last_down=$realtime;
    end
    always @(mosi) last_mosi=$realtime;
    always @(sck) if(monitor && selected) begin
        // Settle all zero-delay cell events before checking. The 1 ps is
        // subtracted from the observed margin, so a coincident MOSI change
        // cannot escape the detector through simulator scheduling order.
        #0.001;
        if(command_test && sck==expected_tx_negedge && $realtime-last_mosi<1.751)
            $fatal(1,"COMMAND_MOSI_SETUP");
        if(!command_test && sck==!(monitor_map_mode[1]^monitor_map_mode[0]) && $realtime-last_mosi<1.751)
            $fatal(1,"PIN_MOSI_SETUP mode=%0d now=%0.3f last=%0.3f",monitor_map_mode,$realtime,last_mosi);
    end
    always @(negedge selected) if(monitor) begin last_cs_up=$realtime;vendor_last_rise=-1e6;end
    always @(sck) if(monitor && selected && model_enabled) begin
        if(first_edge)begin
            if($realtime-cs_asserted<4.0)$fatal(1,"PIN_CS_SETUP");
        end else if($realtime-last_edge+0.001 <
            (command_test ? monitor_cmd_div+1 : monitor_map_div+1)*2*half_ps/1000.0)
            $fatal(1,"PIN_DIVIDER now=%0.3f last=%0.3f cmd=%b map_div=%d cmd_div=%d sck=%b",$realtime,last_edge,command_test,monitor_map_div,monitor_cmd_div,sck);
        last_edge=$realtime;first_edge=0;
    end
    always @(posedge selected) if(monitor) begin
        cs_asserted=$realtime;first_edge=1;
        if($realtime-last_cs_up<20.0) $fatal(1,"PIN_CS_HIGH now=%0.3f last=%0.3f cs=%b",$realtime,last_cs_up,cs);
    end

    task automatic apb(input logic[31:0] a,input bit write,input logic[31:0] data,
                       input logic[3:0] st,input bit expect_error,output logic[31:0] result);
        integer timeout;
        @(negedge clk);#0.002;addr=a;wr=write;wdata=data;strb=st;sel=1;en=0;
        @(negedge clk);#0.002;en=1;timeout=0;
        do begin @(posedge clk);if(++timeout>200000)$fatal(1,"APB timeout %h",a);end while(ready!==1);
        if(error!==expect_error)$fatal(1,"APB error mismatch addr=%h write=%d err=%b expected=%b",a,write,error,expect_error);
        result=rdata;last_access_cycles=timeout+1;transactions++;if(expect_error)errors++;
        @(negedge clk);#0.002;sel=0;en=0;wr=0;
    endtask
    task automatic write_reg(input int off,input logic[31:0] data);
        logic[31:0] ignored;
        apb(REGS_BASE+32'(off),1,data,4'hf,0,ignored);
        if(off==8)monitor_map_mode=data[5:4];
        if(off==16)begin expected_map_mask=NCS'(1)<<data[7:0];expected_cmd_mask=NCS'(1)<<data[15:8];end
        if(off=='h40)expected_map_mask=NCS'(data);
        if(off=='h44)expected_cmd_mask=NCS'(data);
        if(off==12)begin monitor_map_div=data[7:0];monitor_cmd_div=data[15:8];end
    endtask
    task automatic wait_fast;
        integer n;logic[31:0] s;
        n=0;
        do begin apb(REGS_BASE+4,0,0,0,0,s);if((^s)===1'bx)$fatal(1,"STATUS_X status=%h cs=%b sck=%b",s,cs,sck);if(++n>100000)$fatal(1,"OWNER timeout");end while(s[1]);
    endtask
    task automatic wait_done;
        integer n;logic[31:0] s;
        n=0;
        do begin apb(REGS_BASE+4,0,0,0,0,s);if((^s)===1'bx)$fatal(1,"STATUS_X");if(++n>100000)$fatal(1,"CMD timeout");end while(!s[2]);
    endtask
    task automatic command(input logic[127:0] tx,input int bits,input int mode,input bit lsb,input bit keep,
                           output logic[127:0] rx);
        logic[31:0] part;
        monitor_mode=mode;
        expected_tx_negedge=~(mode[1]^mode[0]);expected_rx_negedge=mode[1]^mode[0];
        expected_bits=bits;expected_lsb=lsb;rx_serial_count=0;
        miso_generic=lsb ? slave_tx[0] : slave_tx[bits-1];
        for(int i=0;i<4;i++)write_reg('h20+i*4,tx[i*32+:32]);
        write_reg('h14,32'(bits)|(32'(mode)<<8)|(32'(lsb)<<10)|(32'(keep)<<11)|32'h00021000);
        write_reg('h18,1);wait_done();
        if(irq!==1)$fatal(1,"IRQ missing");
        for(int i=0;i<4;i++)begin apb(REGS_BASE+32'h30+32'(i*4),0,0,0,0,part);rx[i*32+:32]=part;end
        write_reg(4,4);if(irq!==0)$fatal(1,"IRQ W1C");
        if(!keep)wait_fast();
        commands++;
    endtask
    task automatic configure(input logic[31:0] cfg,input int div,input int chip);
        wait_fast();write_reg(8,cfg);wait_fast();write_reg(12,32'h0008_0100|32'(div));wait_fast();
        write_reg(16,32'(chip)|(32'(chip)<<8));wait_fast();
        expected_map_mask=NCS'(1)<<chip;expected_cmd_mask=NCS'(1)<<chip;
    endtask
    function automatic [7:0] byte_at(input logic[31:0] a);
        logic[31:0] x;
        if(VENDOR)begin
            case(a[10:8])
                0:byte_at=0;1:byte_at=255;2:byte_at=85;3:byte_at=170;
                4:byte_at=8'b1<<a[2:0];5:byte_at=~(8'b1<<a[2:0]);
                default:begin x=a*32'h9e3779b1+32'h7f4a7c15;x=x^(x>>16);byte_at=x[7:0]^x[15:8]^x[31:24];end
            endcase
        end else begin x=a*32'h9e3779b1+32'h7f4a7c15;x=x^(x>>16);byte_at=x[7:0]^x[15:8]^x[31:24];end
    endfunction
    task automatic mapped(input logic[31:0] a);
        logic[31:0] got,want;
        for(int i=0;i<4;i++)want[i*8+:8]=byte_at(a+32'(i));
        apb(MAP_BASE+a,0,0,0,0,got);
        if(got!==want)$fatal(1,"MAP_DATA at %h got %h expected %h",a,got,want);
        mapped_reads++;
    endtask

    // Generic pin-only flash/reference SPI slave. No DUT internals are read.
    always @(posedge selected) if(!VENDOR && model_enabled) begin
        edge_count=0;header=0;data_bit=0;rx_serial_count=0;observed_tx=0;observed_bits=0;
        if(cs!==(command_test ? ~expected_cmd_mask : ~expected_map_mask))
            $fatal(1,"CS_SELECT cs=%b cmd_mask=%b map_mask=%b mode=%d",cs,expected_cmd_mask,expected_map_mask,expected_mode);
        if(command_test)
            miso_generic=expected_lsb ? slave_tx[0] : slave_tx[expected_bits-1];
    end
    always @(sck) if(!VENDOR && model_enabled && selected) begin
        if(command_test) begin
            if(sck==!expected_rx_negedge)begin
                if(observed_bits>=expected_bits)$fatal(1,"EXTRA_SERIAL_BIT");
                if(expected_lsb)observed_tx[observed_bits]=mosi_pre;
                else observed_tx={observed_tx[126:0],mosi_pre};
                observed_bits++;
            end
            if(sck==!expected_rx_negedge)rx_serial_count++;
            else if(rx_serial_count<expected_bits)
                miso_generic=expected_lsb ? slave_tx[rx_serial_count] : slave_tx[expected_bits-1-rx_serial_count];
        end else if(sck==!(monitor_map_mode[1]^monitor_map_mode[0]))begin
            if(edge_count<header_bits)begin
                header={header[38:0],mosi};
                if(edge_count==header_bits-1)begin
                    stream_address=header_bits==40 ? header[31:0] : {8'b0,header[23:0]};
                    if((header_bits==40 ? header[39:32] : header[31:24])!==expected_opcode)$fatal(1,"MAP_OPCODE mode=%0d got=%h expected=%h header=%h",monitor_map_mode,header_bits==40?header[39:32]:header[31:24],expected_opcode,header);
                end
                edge_count++;
            end else if(edge_count<header_bits+dummy_bits)begin
                edge_count++;
            end else begin
                data_bit++;
            end
        end else if(edge_count>=header_bits+dummy_bits)begin
            miso_generic=1'(byte_at(stream_address+32'(data_bit/8))>>(7-(data_bit%8)));
        end
    end
    task automatic generic_command(input int bits,input int mode,input bit lsb,input int div,input int chip);
        logic[127:0] rx,mask;
        wait_fast();write_reg(12,32'h0008_0000|(32'(div)<<8));wait_fast();
        write_reg(16,32'(chip)<<8);wait_fast();
        expected_bits=bits;expected_mode=mode;expected_lsb=lsb;expected_chip=chip;
        expected_map_mask=NCS'(1)<<chip;expected_cmd_mask=NCS'(1)<<chip;
        mask=bits==128 ? '1 : (128'b1<<bits)-1;
        expected_tx=128'hd834b7a9_19c3e56f_aa01cc7d_81234567&mask;
        slave_tx=128'h32c0e1f6_809a725b_9955aaf0_7e6132d4&mask;
        observed_bits=0;observed_tx=0;command_test=1;
        command(expected_tx,bits,mode,lsb,0,rx);
        if(observed_bits!=bits || observed_tx!==expected_tx || rx!==slave_tx)
            $fatal(1,"GENERIC_DATA mode=%0d lsb=%0d bits=%0d observed=%h expected=%h rx=%h want=%h count=%0d",mode,lsb,bits,observed_tx,expected_tx,rx,slave_tx,observed_bits);
        command_test=0;
    endtask
    task automatic legacy_edge_command(input int txneg,input int rxneg,input int cpol,
                                        input bit lsb,input logic[NCS-1:0] mask,
                                        input bit auto_cs,input bit zero_length);
        logic[127:0] rx;
        logic[31:0] part;
        integer nbits;
        nbits=zero_length?128:37;
        wait_fast();write_reg(12,32'h00080100);wait_fast();
        write_reg('h44,32'(mask));wait_fast();expected_cmd_mask=mask;
        expected_bits=nbits;expected_mode=cpol*2;expected_lsb=lsb;
        expected_tx_negedge=txneg;expected_rx_negedge=rxneg;
        expected_tx=128'h89abcdef_9bbddff1_adcfe183_01234567;
        slave_tx=128'h76543210_fedcba98_01234567_89abcdef;
        if(nbits<128)begin expected_tx&=(128'b1<<nbits)-1;slave_tx&=(128'b1<<nbits)-1;end
        for(int i=0;i<4;i++)write_reg('h20+i*4,expected_tx[i*32+:32]);
        observed_bits=0;observed_tx=0;rx_serial_count=0;
        miso_generic=lsb?slave_tx[0]:slave_tx[nbits-1];monitor_mode=cpol*2;command_test=1;
        write_reg('h14,(zero_length?0:32'(nbits))|(32'(lsb)<<10)|32'h00002000|
                  (32'(cpol)<<14)|(32'(txneg)<<15)|(32'(rxneg)<<16)|(32'(auto_cs)<<17));
        repeat(4)@(negedge clk);#0.002;
        if(!auto_cs && cs!==~mask)$fatal(1,"OLDIP_ASS_IDLE_CS cs=%b mask=%b",cs,mask);
        write_reg(24,1);wait_done();
        if(observed_bits!=nbits || observed_tx!==expected_tx)
            $fatal(1,"OLDIP_TX_EDGE txneg=%0d rxneg=%0d cpol=%0d got=%h want=%h bits=%0d/%0d",txneg,rxneg,cpol,observed_tx,expected_tx,observed_bits,nbits);
        for(int i=0;i<4;i++)begin apb(REGS_BASE+32'h30+32'(i*4),0,0,0,0,part);rx[i*32+:32]=part;end
        if(rx!==slave_tx)$fatal(1,"OLDIP_RX_EDGE txneg=%0d rxneg=%0d got=%h want=%h",txneg,rxneg,rx,slave_tx);
        if(auto_cs)begin
            if(selected)$fatal(1,"OLDIP_ASS_AUTO_CS");
        end else begin
            if(cs!==~mask)$fatal(1,"OLDIP_ASS_HELD_CS cs=%b mask=%b",cs,mask);
            write_reg(24,2);wait_fast();if(selected)$fatal(1,"OLDIP_ASS_RELEASE");
        end
        write_reg(4,4);command_test=0;
    endtask
    task automatic map_modes_and_endian;
        logic[31:0] got,want;
        wait_fast();
        for(int mode=0;mode<4;mode++)for(int d=0;d<3;d++)begin
            configure(32'h00080b05|(32'(mode)<<4),d,0);
            monitor_map_mode=mode;expected_map_mask=NCS'(1);
            expected_opcode='h0b;header_bits=32;dummy_bits=8;
            mapped(32'h900+32'(mode*4));
            mapped(32'h904+32'(mode*4));
            mapped(32'h908+32'(mode*4));
            mapped(32'ha20+32'(mode*4));
        end
        configure(32'h00080b05,0,0);
        if(NCS>=2)begin
            wait_fast();write_reg('h40,32'h3);wait_fast();expected_map_mask=NCS'(3);
            monitor_map_mode=0;header_bits=32;dummy_bits=8;expected_opcode='h0b;
            mapped('ha00);
        end
        wait_fast();write_reg('h48,1);wait_fast();
        apb(REGS_BASE,0,0,0,0,got);if(got!==32'h00024653)$fatal(1,"READ_ENDIAN_CSR %h",got);
        // READ_ENDIAN changes reads only, including the new IRQ CSR.
        write_reg('h4c,1);
        apb(REGS_BASE+'h4c,0,0,0,0,got);if(got!==32'h01000000)$fatal(1,"ENDIAN_IRQ_WRITE %h",got);
        apb(REGS_BASE+'h4c,1,32'h01000000,15,1,got);
        apb(REGS_BASE+'h4c,0,0,0,0,got);if(got!==32'h01000000)$fatal(1,"ENDIAN_IRQ_INVALID_SIDE_EFFECT");
        apb(REGS_BASE+'h4c,1,0,4'b1000,0,got);
        apb(REGS_BASE+'h4c,0,0,0,0,got);if(got!==32'h01000000)$fatal(1,"ENDIAN_IRQ_PSTRB");
        write_reg('h4c,0);
        apb(MAP_BASE+'hb00,0,0,0,0,got);
        for(int i=0;i<4;i++)want[i*8+:8]=byte_at('hb00+32'(3-i));
        if(got!==want)$fatal(1,"READ_ENDIAN_MAP got=%h want=%h",got,want);
        write_reg('h48,0);wait_fast();
        apb(REGS_BASE+'h48,0,0,0,0,got);if(got!==0)$fatal(1,"ENDIAN_DISABLE got=%h",got);
    endtask
    task automatic manual_idle_release;
        logic[31:0] got;
        for(int mm=0;mm<4;mm++)for(int cm=0;cm<4;cm++)begin
            configure(32'h80b05|(32'(mm)<<4),0,0);
            wait_fast();command_test=1;monitor_mode=cm;expected_bits=8;expected_tx=0;slave_tx=0;
            expected_tx_negedge=~(cm[1]^cm[0]);expected_rx_negedge=cm[1]^cm[0];
            observed_bits=0;write_reg('h14,32'(8)|(32'(cm)<<8));
            repeat(6)@(negedge clk);
            #0.002;if(cs!==~NCS'(1))$fatal(1,"MANUAL_IDLE_ASSERT");
            apb(MAP_BASE+'h600,0,0,0,1,got);
            write_reg('h18,2);wait_fast();
            if(selected || observed_bits!=0)$fatal(1,"MANUAL_IDLE_RELEASE_EDGE mm=%d cm=%d edges=%d",mm,cm,observed_bits);
            command_test=0;write_reg('h14,32'h00020008);
        end
        configure(32'h80b05,0,0);expected_opcode='h0b;dummy_bits=8;header_bits=32;
        mapped('h600);
    endtask
    task automatic legacy_irq_mode_test;
        logic[31:0] status;
        integer timeout;
        wait_fast();write_reg('h4c,1);wait_fast();
        expected_bits=8;expected_lsb=0;expected_tx_negedge=1;expected_rx_negedge=0;
        expected_cmd_mask=NCS'(1);expected_tx=128'h9f;slave_tx=128'h0000000000000000000000000000003c;
        observed_bits=0;observed_tx=0;rx_serial_count=0;miso_generic=0;monitor_mode=0;command_test=1;
        write_reg('h20,32'h0000009f);write_reg('h14,32'h00021008);write_reg(24,1);
        timeout=0;while(irq!==1 && timeout<10000)begin @(posedge clk);timeout++;end
        if(irq!==1 || observed_bits!=8 || observed_tx!==expected_tx)
            $fatal(1,"LEGACY_IRQ_DONE irq=%b bits=%0d tx=%h",irq,observed_bits,observed_tx);
        apb(REGS_BASE+4,0,0,0,0,status);
        if(!status[2] || irq!==0)$fatal(1,"LEGACY_IRQ_ACK status=%h irq=%b",status,irq);
        write_reg(4,4);write_reg('h4c,0);wait_fast();command_test=0;
    endtask
    task automatic held_commands(input int mode,input bit lsb);
        logic[127:0] rx,mask;
        wait_fast();write_reg(12,32'h0008_0100);wait_fast();
        write_reg(16,0);wait_fast();expected_chip=0;command_test=1;
        expected_mode=mode;expected_lsb=lsb;
        for(int chunk=0;chunk<5;chunk++)begin
            expected_bits=chunk==0 ? 8 : 127-chunk;
            mask=(128'b1<<expected_bits)-1;
            expected_tx=(128'h123456789abcdef0fedcba9876543210 >> chunk)&mask;
            slave_tx=(128'hf0e1d2c3b4a5968778695a4b3c2d1e0f >> chunk)&mask;
            observed_bits=0;observed_tx=0;
            if((mode&1)==0)miso_generic=lsb ? slave_tx[0] : slave_tx[expected_bits-1];
            command(expected_tx,expected_bits,mode,lsb,1,rx);
            if(observed_bits!=expected_bits || observed_tx!==expected_tx || rx!==slave_tx)
                $fatal(1,"HELD_DATA mode=%d lsb=%d chunk=%d rx=%h want=%h",mode,lsb,chunk,rx,slave_tx);
            if(!selected)$fatal(1,"HELD_CS_RELEASED");
            apb(MAP_BASE,0,0,0,1,value);
            apb(REGS_BASE+12,1,32'h00080000,15,1,value);
            apb(REGS_BASE+20,1,32'(expected_bits)|32'((mode^1)<<8),15,1,value);
        end
        write_reg(24,2);wait_fast();if(selected)$fatal(1,"RELEASE_FAILED");
        command_test=0;
    endtask
    task automatic busy_errors;
        logic[127:0] rx;
        wait_fast();write_reg(12,32'h00080a00);wait_fast();write_reg(16,0);wait_fast();
        command_test=1;monitor_mode=0;expected_bits=128;expected_mode=0;expected_lsb=0;expected_chip=0;
        expected_tx=0;slave_tx=0;observed_tx=0;observed_bits=0;
        for(int i=0;i<4;i++)write_reg(32+i*4,0);
        write_reg(20,32'h00020080);write_reg(24,1);
        wait(selected);repeat(3)@(posedge clk);
        apb(REGS_BASE+24,1,1,15,1,value); // start while busy
        apb(REGS_BASE+24,1,2,15,1,value); // release while busy
        apb(REGS_BASE+20,1,8,15,1,value);
        apb(REGS_BASE+32,1,0,15,1,value);
        apb(REGS_BASE+48,0,0,0,1,value);
        apb(REGS_BASE+8,1,32'h80b05,15,1,value);
        apb(MAP_BASE,0,0,0,1,value);
        wait_done();wait_fast();command_test=0;
        if(observed_bits!=128)$fatal(1,"BUSY_REJECT_CHANGED_COMMAND");
    endtask
    task automatic reset_in_flight(input bit cmd,input int div,input int offset,input int phase);
        logic[31:0] dummy;
        wait_fast();write_reg(12,32'h00080000|(32'(div)<<8)|32'(div));wait_fast();
        model_enabled=0;command_test=cmd;monitor_mode=0;
        if(cmd)begin
            if(VENDOR)begin write_reg(32,0);write_reg(36,0);write_reg(40,0);write_reg(44,32'h9f000000);end
            write_reg(20,32'h00020080);write_reg(24,1);wait(selected);
        end else begin
            @(negedge clk);#0.002;addr=MAP_BASE+'h1234;sel=1;en=0;wr=0;
            @(negedge clk);#0.002;en=1;
        end
        repeat(offset)@(posedge clk);
        #(phase*half_ps/4000.0+0.123);resetn=0;sel=0;en=0;
        #(0.357+phase*0.211);resetn=1;
        wait_fast();
        if(selected || sck!==0 || irq!==0)$fatal(1,"RESET_RECOVERY");
        model_enabled=1;monitor_map_div=0;monitor_cmd_div=1;command_test=0;expected_chip=0;expected_opcode='h0b;dummy_bits=8;header_bits=32;
        mapped('h684);reset_tests++;
    endtask
    task automatic pause_flash_time(input realtime duration);
        @(negedge clk);#0.002;clock_enable=0;
        #(duration);clock_enable=1;
    endtask
    task automatic vendor_wip(input bit expected);
        logic[127:0] rx;
        command(128'h0500,16,0,0,0,rx);
        if(rx[0]!==expected)$fatal(1,"FLASH_WIP expected=%b got=%h",expected,rx);
    endtask
    task automatic vendor_program_erase;
        logic[127:0] rx,tx;
        logic[31:0] got,want;
        // Page 0x100 starts erased in the independent input image.
        command_test=1;
        command(128'h06,8,0,0,0,rx);
        command(128'h02000100,32,0,0,1,rx);
        for(int chunk=0;chunk<16;chunk++)begin
            tx=0;
            for(int b=0;b<16;b++)tx={tx[119:0],8'((chunk*16+b)^'ha6)};
            command(tx,128,0,0,chunk!=15,rx);
        end
        vendor_wip(1);pause_flash_time(1100000.0);vendor_wip(0);
        command_test=0;configure(32'h80b05,0,0);
        for(int w=0;w<64;w++)begin
            for(int b=0;b<4;b++)want[b*8+:8]=8'((w*4+b)^'ha6);
            apb(MAP_BASE+'h100+32'(w*4),0,0,0,0,got);
            if(got!==want)$fatal(1,"PROGRAM_CONTENT word=%d got=%h want=%h",w,got,want);
            mapped_reads++;
        end
        // Reads beyond the programmed page must retain their original data.
        mapped('hfc);mapped('h200);
        command_test=1;command(128'h06,8,0,0,0,rx);
        command(128'h20000000,32,0,0,0,rx); // 4 KiB subsector erase
        vendor_wip(1);pause_flash_time(3001000000.0);vendor_wip(0);
        command_test=0;configure(32'h80b05,0,0);
        for(int w=0;w<1024;w++)begin
            apb(MAP_BASE+32'(w*4),0,0,0,0,got);
            if(got!==32'hffffffff)$fatal(1,"ERASE_CONTENT word=%d got=%h",w,got);
            mapped_reads++;
        end
        mapped('h1000); // adjacent subsector unchanged
        command_test=1;
        command(128'h8500,16,0,0,0,rx); // volatile read configuration
        if(rx[7:4]!==4'hf)$fatal(1,"VCR_DEFAULT %h",rx);
        command(128'h06,8,0,0,0,rx);command(128'h814b,16,0,0,0,rx);
        pause_flash_time(2000000.0);
        command(128'h8500,16,0,0,0,rx);if(rx[7:0]!==8'h4b)$fatal(1,"VCR_WRITE %h",rx);
        // A four-dummy fast-read requires a lower SCK than eight-dummy mode.
        command_test=0;configure(32'h40b05,half_ps<4000 ? 1 : 0,0);mapped('h1600);
        command_test=1;command(128'h06,8,0,0,0,rx);command(128'h818b,16,0,0,0,rx);
        pause_flash_time(2000000.0);
        command_test=0;configure(32'h80b05,0,0);mapped('h1604);
    endtask
    initial begin
        logic[127:0] rx;
        #50;vcc=3300;
        #2000;@(negedge clk);#0.002;resetn=1;monitor=1;
        wait_fast();
        apb(REGS_BASE,0,0,0,0,value);if(value!==32'h53460200)$fatal(1,"ABI_ID");
        apb(REGS_BASE+1,0,0,0,1,value);apb(REGS_BASE+'h80,0,0,0,1,value);
        apb(MAP_BASE,1,32'h12345678,15,1,value);apb(MAP_BASE+2,0,0,0,1,value);
        apb(MAP_BASE+MAP_BYTES,0,0,0,1,value);
        apb(REGS_BASE+12,1,0,15,1,value);
        apb(REGS_BASE+16,1,32'hffffffff,15,1,value);
        apb(REGS_BASE+20,1,32'h00020000,15,0,value);
        apb(REGS_BASE+20,1,129,15,1,value);
        apb(REGS_BASE,1,0,15,1,value);
        apb(REGS_BASE+24,1,3,15,1,value);
        apb(REGS_BASE+24,1,32'hffffffff,0,0,value);
        apb(REGS_BASE+4,1,32'hffffffff,0,0,value);
        apb(REGS_BASE+48,1,0,15,1,value);
        apb(REGS_BASE+32,1,32'h12345678,15,0,value);
        apb(REGS_BASE+32,1,32'hff00aa00,4'b1010,0,value);
        apb(REGS_BASE+32,0,0,0,0,value);if(value!==32'hff34aa78)$fatal(1,"PSTRB");
        apb(REGS_BASE+28,0,0,0,0,value);if(value!==(32'h00028000|32'(NCS)))$fatal(1,"CAPABILITIES");
        apb(REGS_BASE+4,0,0,0,0,value);if(!value[3])$fatal(1,"ERROR_STICKY");
        write_reg(4,8);apb(REGS_BASE+4,0,0,0,0,value);if(value[3])$fatal(1,"ERROR_CLEAR");
        for(int d=0;d<3;d++)begin
            configure(32'h00080b05,d,0);dummy_bits=8;header_bits=32;expected_opcode=8'h0b;
            for(int i=0;i<80;i++)mapped(32'h600+32'(i*4));
            mapped('hffc);mapped('h1000);mapped('h600);mapped('h600);mapped('hfffffc);mapped(0);
            configure(32'h00000305,d+1,0);dummy_bits=0;expected_opcode=8'h03;
            for(int i=0;i<12;i++)mapped(32'h700+32'(i*4));
        end
        configure(32'h80b00,0,0);
        apb(MAP_BASE,0,0,0,1,value);
        configure(32'h80b05,0,0);dummy_bits=8;expected_opcode='h0b;
        mapped('h600);$display("PERF initial_cycles=%0d",last_access_cycles);
        mapped('h604);$display("PERF sequential_cycles=%0d",last_access_cycles);
        mapped('h700);$display("PERF random_cycles=%0d",last_access_cycles);
        if(!VENDOR)begin
            for(int mode=0;mode<4;mode++)for(int lsb=0;lsb<2;lsb++)
                for(int d=0;d<3;d++)for(int b=1;b<=128;b=GATE && b>=8 ? b+8 : b+1)
                    generic_command(b,mode,1'(lsb),d,(mode+lsb)%NCS);
            generic_command(127,0,0,255,0);
            for(int cpol=0;cpol<2;cpol++)for(int txedge=0;txedge<2;txedge++)
                for(int rxedge=0;rxedge<2;rxedge++)for(int lsb=0;lsb<2;lsb++)
                    legacy_edge_command(txedge,rxedge,cpol,1'(lsb),NCS>=2?NCS'(3):NCS'(1),1,0);
            legacy_edge_command(1,0,0,0,NCS'(1),0,1);
            map_modes_and_endian();
            legacy_irq_mode_test();
            manual_idle_release();
            for(int mode=0;mode<4;mode++)for(int lsb=0;lsb<2;lsb++)held_commands(mode,1'(lsb));
            busy_errors();
            for(int dummy=0;dummy<4;dummy++)begin
                dummy_bits=dummy==0 ? 1 : dummy==1 ? 8 : dummy==2 ? 31 : 255;
                header_bits=40;expected_opcode='h0c;expected_chip=NCS-1;
                configure(32'(dummy_bits<<16)|32'h0c07,dummy,NCS-1);
                for(int i=0;i<12;i++)mapped((32'h01000600+32'(i*4))&(MAP_BYTES-1));
            end
            expected_chip=0;expected_opcode='h0b;header_bits=32;dummy_bits=8;
            configure(32'h80b01,0,0); // streaming disabled
            for(int i=0;i<16;i++)mapped(32'h600+32'(i*4));
            for(int cmd=0;cmd<2;cmd++)for(int d=0;d<3;d++)
                for(int off=0;off<32;off++)reset_in_flight(1'(cmd),d==0?0:d==1?3:255,off,off%4);
            configure(32'h80b05,0,0);
            for(int i=0;i<512;i++)mapped(32'($urandom)&32'h00fffffc);
        end else begin
            command_test=1;
            command(128'h9f000000,32,3,0,0,rx);
            if(rx[23:0]!==24'h20ba18)$fatal(1,"RDID got %h",rx);
            command(128'h0600>>8,8,0,0,0,rx);
            command(128'h0500,16,0,0,0,rx);
            if(!rx[1])$fatal(1,"WREN/WEL");
            command(128'h04,8,0,0,0,rx);
            command(128'h0500,16,0,0,0,rx);
            if(rx[1])$fatal(1,"WRDI/WEL");
            command_test=0;
            configure(32'h00080b05,0,0);mapped('h600);
            for(int cmd=0;cmd<2;cmd++)for(int off=0;off<160;off++)
                reset_in_flight(1'(cmd),0,off,off%4);
            vendor_program_erase();
        end
        $display("IP_PASS apb=%0d mapped=%0d commands=%0d errors=%0d resets=%0d vendor=%0d",transactions,mapped_reads,commands,errors,reset_tests,VENDOR);
        $finish;
    end
    initial begin #10000000000;$fatal(1,"GLOBAL_TIMEOUT");end
endmodule
