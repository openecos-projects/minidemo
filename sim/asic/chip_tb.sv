`timescale 1ns/1ps
module chip_tb;
    reg clk=0, reset=1, uart_rx=1, spi_miso=1;
    wire uart_tx, spi_cs_n, spi_sck, spi_mosi, fault;
    wire ref_tx, ref_cs, ref_sck, ref_mosi, ref_fault;
    asic_top dut(.*);
    asic_top_functional ref_dut(.clk(clk),.reset(reset),.uart_rx(uart_rx),
        .spi_miso(spi_miso),.uart_tx(ref_tx),.spi_cs_n(ref_cs),
        .spi_sck(ref_sck),.spi_mosi(ref_mosi),.fault(ref_fault));
    always #10 clk=~clk;
    // Compare the actual vendor-cell chip with the Verilator pad adapter.
    // Both instantiate the same full SoC; compare all external outputs.
    always @(uart_tx or spi_cs_n or spi_sck or spi_mosi or fault or
             ref_tx or ref_cs or ref_sck or ref_mosi or ref_fault) begin
        #0.02;
        if ($time > 20 && {uart_tx,spi_cs_n,spi_sck,spi_mosi,fault} !==
            {ref_tx,ref_cs,ref_sck,ref_mosi,ref_fault})
            $fatal(1,"vendor/adapter chip pin mismatch at %t: %b vs %b",$time,
                   {uart_tx,spi_cs_n,spi_sck,spi_mosi,fault},
                   {ref_tx,ref_cs,ref_sck,ref_mosi,ref_fault});
    end

    reg [7:0] memory[0:65535];
    reg [31:0] header;
    integer edges=0, address=0, words=0, epoch=0;
    integer reset_at=0;
    string image;
    initial begin
        if (!$value$plusargs("image=%s",image)) $fatal(1,"missing image");
        $readmemh(image,memory);
        if ($value$plusargs("reset_at=%d",reset_at)) begin end
        // Sweep narrow asynchronous reset pulses at multiple clock phases.
        #101 reset=0;
        for(integer i=0;i<20;i=i+1) begin
            #(23.1+i*0.37) reset=1;
            #0.7;
            if(dut.reset_sync !== 2'b11) $fatal(1,"short reset assertion lost");
            reset=0;
            @(posedge clk); #0.1;
            if(dut.reset_sync !== 2'b10) $fatal(1,"reset released too early");
            @(posedge clk); #0.1;
            if(dut.reset_sync !== 2'b00) $fatal(1,"reset did not release");
        end
        // Discard partially executed startup and begin the scored boot.
        reset=1; #400; reset=0;
        if(reset_at>0) begin
            #(reset_at) reset=1; #400; reset=0;
        end
    end
    initial begin #40000000; $fatal(1,"chip UART timeout"); end

    always @(posedge reset) epoch=epoch+1;
    always @(negedge spi_cs_n) begin header=0;edges=0; end
    always @(posedge spi_sck) if(!spi_cs_n) begin
        if(edges<32) begin
            header={header[30:0],spi_mosi};
            if(edges==31) begin
                if(header[31:24]!==8'h0b) $fatal(1,"bad flash opcode");
                address=header[23:0];
                if(address[1:0]!=0) $fatal(1,"unaligned flash address");
            end
        end
        if(edges>=40 && (edges-40)%32==31) words=words+1;
        edges=edges+1;
    end
    always @(negedge spi_sck) if(!spi_cs_n && edges>=40)
        spi_miso <= #5 memory[(address+(edges-40)/8)%65536][7-(edges-40)%8];

    localparam [87:0] EXPECTED=88'h68656c6c6f2065636f730a;
    reg [7:0] byte_rx;
    integer pos=0, frame_epoch;
    always @(posedge reset) pos=0;
    initial forever begin
        @(negedge uart_tx);
        if(!reset && dut.reset_sync==0) begin
            frame_epoch=epoch;
            #(432*20/2);
            if(epoch==frame_epoch && uart_tx!==0) $fatal(1,"bad UART start");
            for(integer bit_index=0;bit_index<8;bit_index=bit_index+1) begin
                #(432*20); byte_rx[bit_index]=uart_tx;
            end
            #(432*20);
            if(epoch==frame_epoch) begin
                if(uart_tx!==1) $fatal(1,"bad UART stop");
                if(byte_rx!==EXPECTED[87-pos*8 -: 8])
                    $fatal(1,"UART byte mismatch at %d: got=%h",pos,byte_rx);
                pos=pos+1;
                if(pos==11) begin
                    #(12*432*20);
                    if(fault!==0 || words==0 || uart_tx!==1) $fatal(1,"invalid chip completion");
                    $display("CHIP_VENDOR_PASS reset_at=%0d words=%0d",reset_at,words);
                    $finish;
                end
            end
        end
    end
endmodule
