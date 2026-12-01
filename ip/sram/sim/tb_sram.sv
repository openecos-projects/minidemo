`timescale 1ns/1ps
module tb_sram;
    parameter integer BANK_WORDS = 512;
    localparam integer WORDS=8192;
    reg clk=0;
    always #10 clk=~clk;
    reg reset=1, req_valid=0, req_write=0, rsp_ready=0;
    reg [31:0] req_addr=0, req_wdata=0;
    reg [3:0] req_wstrb=0;
    wire req_ready, rsp_valid, rsp_error;
    wire [31:0] rsp_rdata;
    wire ref_ready, ref_valid, ref_error;
    wire [31:0] ref_data;
    cx55_sram #(.BANK_WORDS(BANK_WORDS), .SIM_MODEL(1)) fast (
        .clk(clk), .reset(reset), .req_valid(req_valid), .req_ready(req_ready),
        .req_addr(req_addr), .req_write(req_write), .req_wdata(req_wdata),
        .req_wstrb(req_wstrb), .rsp_valid(rsp_valid), .rsp_ready(rsp_ready),
        .rsp_rdata(rsp_rdata), .rsp_error(rsp_error)
    );
    cx55_sram #(.BANK_WORDS(BANK_WORDS)) vendor (
        .clk(clk), .reset(reset), .req_valid(req_valid), .req_ready(ref_ready),
        .req_addr(req_addr), .req_write(req_write), .req_wdata(req_wdata),
        .req_wstrb(req_wstrb), .rsp_valid(ref_valid), .rsp_ready(rsp_ready),
        .rsp_rdata(ref_data), .rsp_error(ref_error)
    );
    reg [7:0] bytes [0:WORDS*4-1];
    reg pending=0, expected_error=0;
    reg request_accepted=0;
    reg [31:0] expected_data;
    integer requests=0, responses=0, aborted=0;
    reg [31:0] rng=32'h6bf934a1;
    function automatic [31:0] random32(input [31:0] state);
        reg [31:0] t;
        begin t=state^(state<<13); t=t^(t>>17); random32=t^(t<<5); end
    endfunction

    // Check at the consuming edge, after the previous macro read had a full cycle.
    always @(posedge clk) begin: scoreboard
        integer offset;
        request_accepted = req_valid && req_ready;
        if ({req_ready,rsp_valid,rsp_error} !== {ref_ready,ref_valid,ref_error})
            $fatal(1,"handshake/model mismatch");
        if (reset) begin
            if (pending) aborted=aborted+1;
            pending=0;
        end else begin
            if (rsp_valid !== pending) $fatal(1,"lost/extra response");
            if (pending) begin
                if (rsp_error !== expected_error || ref_error !== expected_error)
                    $fatal(1,"wrong error response");
                if (rsp_rdata !== expected_data || ref_data !== expected_data)
                    $fatal(1,"data mismatch response %d fast=%h vendor=%h expected=%h",
                           responses,rsp_rdata,ref_data,expected_data);
                if (rsp_ready) begin pending=0; responses=responses+1; end
            end
            if (req_valid && req_ready) begin
                if (pending) $fatal(1,"overwrote stalled response");
                requests=requests+1;
                pending=1;
                expected_error=req_addr<32'h80000000 || req_addr>=32'h80008000 || req_addr[1:0]!=0;
                offset=int'(req_addr-32'h80000000);
                expected_data=0;
                if (!expected_error) begin
                    if (req_write) begin
                        for (integer b=0;b<4;b=b+1)
                            if (req_wstrb[b]) bytes[offset+b]=req_wdata[8*b+:8];
                    end else begin
                        for (integer b=0;b<4;b=b+1)
                            expected_data[8*b+:8]=bytes[offset+b];
                    end
                end
            end
        end
    end

    task automatic drive(input bit wr,input [31:0] addr,input [31:0] data,input [3:0] mask);
        begin
            @(negedge clk);
            req_valid=1; req_write=wr; req_addr=addr; req_wdata=data;
            req_wstrb=mask; rsp_ready=1;
            @(posedge clk);
            while (!req_ready) @(posedge clk);
        end
    endtask

    initial begin
        repeat(3) @(negedge clk);
        reset=0;
        // Read undefined data first; four-state comparison must preserve X bytes.
        drive(0,32'h80000000,0,0);
        for (integer i=0;i<WORDS;i=i+1) drive(1,32'h80000000+4*i,32'h9e3779b9^i,15);
        for (integer i=0;i<WORDS;i=i+1) drive(0,32'h80000000+4*i,0,0);
        for (integer bank=0;bank<WORDS/BANK_WORDS;bank=bank+1)
            for (integer mask=0;mask<16;mask=mask+1) begin
                drive(1,32'h80000000+4*(bank*BANK_WORDS+BANK_WORDS-1),32'h17ac59e0^mask,4'(mask));
                drive(0,32'h80000000+4*(bank*BANK_WORDS+BANK_WORDS-1),0,0);
            end
        drive(1,32'h80008000,32'hbadbad00,15);
        drive(0,32'h7ffffffc,0,0);
        drive(1,32'h80000001,32'hffffffff,15);
        // Hold each blocked request stable; arbitrary payload changes while idle.
        for (integer i=0;i<40000;i=i+1) begin
            @(negedge clk);
            rng=random32(rng);
            if (!req_valid || request_accepted || reset) begin
                req_valid=rng[0] | rng[1];
                req_write=rng[2];
                req_addr=32'h80000000+((rng>>3)%WORDS)*4;
                req_wdata=random32(rng);
                req_wstrb=rng[22:19];
            end
            rsp_ready=rng[23]|rng[24];
            reset=i%1999==0;
        end
        @(negedge clk); reset=0; rsp_ready=1;
        // Keep the last possibly blocked request until it is accepted.
        @(posedge clk); while(req_valid && !req_ready) @(posedge clk);
        @(negedge clk); req_valid=0;
        repeat(3) @(negedge clk);
        if (pending || requests != responses+aborted) $fatal(1,"transaction accounting");
        $display("SRAM_PASS bank_words=%0d requests=%0d responses=%0d reset_aborts=%0d",BANK_WORDS,requests,responses,aborted);
        $finish;
    end
    initial begin #2000000; $fatal(1,"timeout"); end
endmodule
