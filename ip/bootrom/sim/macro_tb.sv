`timescale 1ns/1ps
module tb;
    parameter integer LATENCY=1;
    reg clk=0,reset=1,req_valid=0,req_write=0,rsp_ready=0;
    reg [31:0] req_addr=0;
    wire req_ready,rsp_valid,rsp_error;
    wire [31:0] rsp_rdata;
    reg [31:0] expected[0:1023];
    reg [8*1024-1:0] romcode;
    integer i,held=0,streamed=0;

    ecos_bootrom #(.READ_LATENCY(LATENCY)) dut(
        .clk(clk),.reset(reset),.req_valid(req_valid),.req_ready(req_ready),
        .req_addr(req_addr),.req_write(req_write),.rsp_valid(rsp_valid),
        .rsp_ready(rsp_ready),.rsp_rdata(rsp_rdata),.rsp_error(rsp_error)
    );
    always #5 clk=~clk;

    task fail(input [8*160-1:0] reason);
        begin $display("ROM_MACRO_BUS_FAIL latency=%0d %0s",LATENCY,reason);$fatal(1);end
    endtask

    task transaction(input [31:0] address,input bit write_access,input bit should_error,input integer word_index,input bit hold_response);
        reg [31:0] saved;
        integer n;
        begin
            @(negedge clk);req_addr=address;req_write=write_access;req_valid=1;
            while(!req_ready)@(negedge clk);
            @(posedge clk);#2;req_valid=0;req_write=0;
            if(LATENCY==2)begin @(posedge clk);#2;end
            if(!rsp_valid)fail("response valid missing");
            if(rsp_error!==should_error)fail("response error mismatch");
            if(should_error)begin if(rsp_rdata!==0)fail("error response data was not zero");end
            else if(rsp_rdata!==expected[word_index])fail("ROM data mismatch");
            saved=rsp_rdata;
            if(hold_response)begin
                for(n=0;n<3;n=n+1)begin
                    @(posedge clk);#2;
                    if(!rsp_valid || rsp_rdata!==saved)fail("backpressured response changed");
                    held=held+1;
                end
            end
            @(negedge clk);rsp_ready=1;
            @(posedge clk);#2;rsp_ready=0;
            if(rsp_valid)fail("response did not retire");
        end
    endtask

    initial begin
        if(!$value$plusargs("ROMCODE=%s",romcode))fail("ROMCODE plusarg missing");
        $readmemb(romcode,expected);
        repeat(3)@(negedge clk);
        reset=0;
        for(i=0;i<1024;i=i+1)
            transaction(32'h00010000+4*i,0,0,i,(i%37)==0);
        transaction(32'h00010001,0,1,0,0);
        transaction(32'h00011000,0,1,0,0);
        transaction(32'h00010000,1,1,0,0);
        transaction(32'h00010ffc,0,0,1023,0);

        // One accepted request and response per clock, including address
        // changes on every cycle, exercises the synchronous macro boundary.
        if(LATENCY==1)begin
            @(negedge clk);rsp_ready=1;req_valid=1;
            for(i=0;i<64;i=i+1)begin
                req_addr=32'h00010000+4*((i*17)%1024);
                if(!req_ready)fail("continuous stream was not ready");
                @(posedge clk);#2;
                if(!rsp_valid || rsp_error || rsp_rdata!==expected[(i*17)%1024])fail("continuous stream response mismatch");
                streamed=streamed+1;
                @(negedge clk);
            end
            req_valid=0;
            @(posedge clk);#2;
            if(rsp_valid)fail("continuous stream did not drain");
            @(negedge clk);rsp_ready=0;
        end

        @(negedge clk);req_addr=32'h00010020;req_valid=1;
        while(!req_ready)@(negedge clk);
        @(posedge clk);#2;req_valid=0;
        reset=1;@(posedge clk);#2;
        if(rsp_valid || rsp_error)fail("reset did not clear the response state");
        @(negedge clk);reset=0;
        transaction(32'h00010000,0,0,0,0);
        $display("ROM_MACRO_BUS_PASS latency=%0d words=1024 errors=3 held_cycles=%0d streamed=%0d",LATENCY,held,streamed);
        $finish;
    end
endmodule
