// Drive the real peripheral bridge. No CPU, firmware or replacement IP models.
`timescale 1ns/1ps
module ip_contract_tb;
    reg clk=0, reset=1, req_valid=0, rsp_ready=0, req_write=0, req_fetch=0;
    reg [31:0] req_addr=0, req_wdata=0;
    reg [3:0] req_wstrb=0, req_rmask=0;
    reg [7:0] gpio_i=0;
    wire [7:0] gpio_o, gpio_oe;
    wire req_ready, rsp_valid, rsp_error, software_reset_req;
    wire [31:0] rsp_rdata;
    integer count=0, reset_pulses=0;
    always #5 clk = !clk;
    always @(posedge clk) if (software_reset_req) reset_pulses=reset_pulses+1;
    initial #1000000 $fatal(1, "MMIO timeout at %h", req_addr);

    rv32_peripherals dut(
        .clk(clk), .reset(reset), .reset_cause(3'b001), .software_reset_req(software_reset_req),
        .req_valid(req_valid), .req_ready(req_ready), .req_addr(req_addr), .req_write(req_write),
        .req_wdata(req_wdata), .req_fetch(req_fetch), .req_wstrb(req_wstrb), .req_rmask(req_rmask),
        .rsp_valid(rsp_valid), .rsp_ready(rsp_ready), .rsp_rdata(rsp_rdata), .rsp_error(rsp_error),
        .gpio_i(gpio_i), .gpio_o(gpio_o), .gpio_oe(gpio_oe), .uart_rx(1'b1),
        .spi_miso(1'b0), .i2c_scl_i(1'b1), .i2c_sda_i(1'b1)
    );
    `include "ip_ports.svh"

    task automatic transfer(input [31:0] addr, input wr, fetch, input [3:0] mask,
                            input [31:0] data, selected, input error, zero_read);
        reg [31:0] saved, address;
        begin
            @(negedge clk);
            if (req_ready !== 1 || rsp_valid !== 0) $fatal(1,"not idle");
            req_valid=1; req_addr=addr; req_write=wr; req_fetch=fetch; req_wdata=data;
            req_wstrb=wr ? mask : 0; req_rmask=wr ? 0 : mask;
            @(negedge clk);
            req_valid=0; req_addr=~addr; req_write=!wr; req_wdata=~data;
            req_wstrb=0; req_rmask=0;
            if (selects !== selected || dut.active !== (selected != 0) || dut.penable !== 0)
                $fatal(1,"decode %h mask %h write %b fetch %b got %h expected %h",
                       addr,mask,wr,fetch,selects,selected);
            if (selected != 0) begin
                address=addr;
                if (dut.uart_select)
                    case (mask)
                        2: address[1:0]=1;
                        4: address[1:0]=2;
                        8: address[1:0]=3;
                        default: address[1:0]=0;
                    endcase
                @(negedge clk);
                if (dut.penable !== 1) $fatal(1,"missing ACCESS %h",addr);
                while (rsp_valid === 0) begin
                    if (selects !== selected || dut.penable !== 1 || dut.active !== 1 ||
                        dut.address !== address || dut.strobes !== (wr ? mask : 0) ||
                        dut.write_data !== data || dut.write_access !== wr || req_ready !== 0)
                        $fatal(1,"APB ACCESS %h",addr);
                    @(negedge clk);
                end
            end
            if (rsp_valid !== 1 || rsp_error !== error || (zero_read && rsp_rdata !== 0))
                $fatal(1,"response %h mask %h write %b fetch %b data %h error %b expected %b",
                       addr,mask,wr,fetch,rsp_rdata,rsp_error,error);
            saved=rsp_rdata;
            repeat (2) begin
                @(negedge clk);
                if (rsp_valid !== 1 || rsp_error !== error || rsp_rdata !== saved ||
                    req_ready !== 0 || dut.active !== 0) $fatal(1,"stalled response %h",addr);
            end
            rsp_ready=1;
            @(negedge clk);
            rsp_ready=0;
            if (rsp_valid !== 0 || req_ready !== 1) $fatal(1,"duplicate response %h",addr);
            count=count+1;
        end
    endtask

    task automatic restart;
        begin
            reset=1; req_valid=0;
            repeat (2) @(negedge clk);
            if (req_ready !== 0 || rsp_valid !== 0 || gpio_oe !== 0 || dut.external_irq !== 0)
                $fatal(1,"reset did not suppress bus or IRQ");
            reset=0;
            repeat (10) @(negedge clk);
            if (req_ready !== 1 || rsp_valid !== 0) $fatal(1,"stale reset response");
        end
    endtask

    initial begin
        restart();
        `include "ip_cases.svh"
        $display("IP_CONTRACT_PASS transactions=%0d",count);
        $finish;
    end
endmodule
