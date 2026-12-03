`timescale 1ns/1ps
module vendor_tb;
    reg clk=0,resetn=0;
    always #5 clk=~clk;
    reg [31:0] address=0,wdata=0;
    reg select=0,enable=0,write_access=0;
    wire [31:0] rdata;
    wire ready,error,irq,scl_out,sda_out,scl_release,sda_release;
    tri1 scl,sda;
    assign scl=scl_release ? 1'bz : 1'b0;
    assign sda=sda_release ? 1'bz : 1'b0;
    ecos_i2c dut(.apb4_pclk(clk),.apb4_presetn(resetn),.apb4_paddr(address),
        .apb4_pwdata(wdata),.apb4_pstrb(4'hf),.apb4_pprot(3'b0),
        .apb4_psel(select),.apb4_penable(enable),.apb4_pwrite(write_access),
        .apb4_prdata(rdata),.apb4_pready(ready),.apb4_pslverr(error),
        .i2c_scl_i(scl),.i2c_sda_i(sda),.i2c_scl_o(scl_out),.i2c_sda_o(sda_out),
        .i2c_scl_dir_o(scl_release),.i2c_sda_dir_o(sda_release),.i2c_irq_o(irq));
    AT24C04 memory(.SDA(sda),.SCL(scl),.WP(1'b0));
    task automatic apb(input bit wr,input integer addr,input reg [31:0] data,output reg[31:0] value);
        @(negedge clk);address=addr;wdata=data;write_access=wr;select=1;enable=0;
        @(negedge clk);enable=1;#1;
        if(ready!==1 || error!==0)$fatal(1,"APB response");
        value=rdata;
        @(negedge clk);select=0;enable=0;
    endtask
    task automatic wr(input integer addr,input reg[31:0] data);
        reg[31:0] ignored;apb(1,addr,data,ignored);
    endtask
    task automatic command(input reg[7:0] cmd,output reg[31:0] status);
        integer count;
        wr(16,{24'b0,cmd});count=0;
        do begin
            apb(0,20,0,status);count=count+1;
            if(count>300000)$fatal(1,"I2C command timeout");
        end while(!(status[0] && !status[1]));
        if(status[5])$fatal(1,"arbitration lost");
        wr(16,1);
    endtask
    task automatic send(input reg[7:0] data,input bit sta,input bit sto);
        reg[31:0] status;
        wr(8,{24'b0,data});command(8'h10|(sta?8'h80:0)|(sto?8'h40:0),status);
        if(status[7])$fatal(1,"AT24 unexpectedly NACKed %h",data);
    endtask
    integer i,divisor=249;
    reg[31:0] status,value;
    initial begin
        if($value$plusargs("divisor=%d",divisor))begin end
        #2;resetn=1;#2;resetn=0;repeat(5)@(negedge clk);resetn=1;
        wr(4,divisor);wr(0,8'hc0);#20000;
        // Same-page writes, followed by the model's full internal write time.
        send(8'ha0,1,0);send(8'h20,0,0);
        for(i=0;i<8;i=i+1)send(8'(i*29+7),0,i==7);
        #11000000;
        send(8'ha0,1,0);send(8'h20,0,0);send(8'ha1,1,0);
        for(i=0;i<8;i=i+1)begin
            command(i==7?8'h68:8'h20,status);apb(0,12,0,value);
            if(value!==32'((i*29+7)&255))$fatal(1,"AT24 data %0d expected %h actual %h",i,(i*29+7)&255,value);
        end
        #20000;
        if(scl!==1 || sda!==1)$fatal(1,"bus did not release");
        $display("I2C_VENDOR_PASS bytes=8 divisor=%0d",divisor);$finish;
    end
    initial begin #50000000;$fatal(1,"vendor timeout");end
endmodule
