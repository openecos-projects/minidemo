// Development integration. SRAM executable at 0x80000000..0x8000ffff.
module rv32_soc #(
    parameter bit SRAM_SIM_MODEL=0
) (
    input wire clk,reset,
    input wire [7:0] gpio_i,
    output wire [7:0] gpio_o,gpio_oe,
    input wire uart_rx,
    output wire uart_tx,
    output wire spi_cs_n,spi_sck,spi_mosi,
    input wire spi_miso,
    input wire i2c_scl_i,i2c_sda_i,
    output wire i2c_scl_release,i2c_sda_release,
    output logic fault
);
    wire system_reset,wdg_reset_req,software_reset_req;
    wire [2:0] reset_cause,reset_cause_clear;
    ecos_reset_ctrl reset_controller (
        .clk(clk),.cold_reset(reset),.wdg_req(wdg_reset_req),.sw_req(software_reset_req),
        .clear_cause(reset_cause_clear),.sys_reset(system_reset),.cause(reset_cause)
    );
    wire i_req_valid,i_req_ready,i_rsp_valid,i_rsp_ready,i_rsp_error;
    wire [31:0] i_req_addr,i_rsp_data;
    wire d_req_valid,d_req_ready,d_rsp_valid,d_rsp_ready,d_rsp_error,d_req_write;
    wire [31:0] d_req_addr,d_req_wdata,d_rsp_data;
    wire [3:0] d_req_wstrb,d_req_rmask;
    wire uart_irq,timer_irq,software_irq,i2c_irq,external_irq;
    wire trace_valid,trace_trap,trace_interrupt;
    wire [31:0] trace_cause;
    rv32_core #(.RESET_PC(32'h00010000)) cpu (
        .clk(clk),.reset(system_reset),.irq_external(external_irq),.irq_timer(timer_irq),.irq_software(software_irq),
        .i_req_valid(i_req_valid),.i_req_ready(i_req_ready),.i_req_addr(i_req_addr),
        .i_rsp_valid(i_rsp_valid),.i_rsp_ready(i_rsp_ready),.i_rsp_data(i_rsp_data),.i_rsp_error(i_rsp_error),
        .d_req_valid(d_req_valid),.d_req_ready(d_req_ready),.d_req_addr(d_req_addr),
        .d_req_wdata(d_req_wdata),.d_req_write(d_req_write),.d_req_wstrb(d_req_wstrb),.d_req_rmask(d_req_rmask),
        .d_rsp_valid(d_rsp_valid),.d_rsp_ready(d_rsp_ready),.d_rsp_data(d_rsp_data),.d_rsp_error(d_rsp_error),
        .trace_valid(trace_valid),.trace_order(),.trace_pc(),.trace_next_pc(),.trace_insn(),
        .trace_rs1(),.trace_rs2(),.trace_rd(),.trace_rs1_data(),.trace_rs2_data(),.trace_rd_data(),
        .trace_trap(trace_trap),.trace_interrupt(trace_interrupt),.trace_cause(trace_cause),.trace_tval(),
        .trace_mem_addr(),.trace_mem_rdata(),.trace_mem_wdata(),.trace_mem_rmask(),.trace_mem_wmask()
    );
    always @(posedge clk)
        if(system_reset)fault<=0;
        else if(trace_valid && trace_trap && !trace_interrupt && trace_cause!=11 && trace_cause!=3)fault<=1;

    wire [1:0] i_target=i_req_addr[31:12]==20'h00010 ? 2'd3 : i_req_addr[31:15]==17'h10000 ? 2'd0 :
                        i_req_addr[31:15]==17'h10001 ? 2'd1 : 2'd2;
    wire [1:0] d_target=d_req_addr[31:12]==20'h00010 ? 2'd3 : d_req_addr[31:15]==17'h10000 ? 2'd0 :
                        d_req_addr[31:15]==17'h10001 ? 2'd1 : 2'd2;
    logic [1:0] i_response_target,d_response_target;
    wire [3:0] i_ready,d_ready,i_valid,d_valid,i_error,d_error;
    wire [31:0] i_data[4],d_data[4];
    assign i_req_ready=i_ready[i_target];
    assign d_req_ready=d_ready[d_target];
    assign i_rsp_valid=i_valid[i_response_target];
    assign d_rsp_valid=d_valid[d_response_target];
    assign i_rsp_data=i_data[i_response_target];
    assign d_rsp_data=d_data[d_response_target];
    assign i_rsp_error=i_error[i_response_target];
    assign d_rsp_error=d_error[d_response_target];
    always @(posedge clk) begin
        if(system_reset)begin i_response_target<=0;d_response_target<=0;end
        else begin
            if(i_req_valid && i_req_ready)i_response_target<=i_target;
            if(d_req_valid && d_req_ready)d_response_target<=d_target;
        end
    end
    for(genvar target=0;target<4;target=target+1)begin: targets
        wire request,ready,write_access,fetch_access,response,response_ready,error;
        wire [31:0] address,write_data,read_data;
        wire [3:0] write_strobes,read_mask;
        rv32_bus_arb arbiter (
            .clk(clk),.reset(system_reset),
            .i_valid(i_req_valid && i_target==2'(target)),.i_ready(i_ready[target]),.i_addr(i_req_addr),
            .i_rsp_valid(i_valid[target]),.i_rsp_ready(i_rsp_ready && i_response_target==2'(target)),
            .i_rdata(i_data[target]),.i_error(i_error[target]),
            .d_valid(d_req_valid && d_target==2'(target)),.d_ready(d_ready[target]),
            .d_addr(d_req_addr),.d_wdata(d_req_wdata),.d_write(d_req_write),.d_wstrb(d_req_wstrb),.d_rmask(d_req_rmask),
            .d_rsp_valid(d_valid[target]),.d_rsp_ready(d_rsp_ready && d_response_target==2'(target)),
            .d_rdata(d_data[target]),.d_error(d_error[target]),
            .req_valid(request),.req_ready(ready),.req_addr(address),.req_wdata(write_data),
            .req_write(write_access),.req_fetch(fetch_access),.req_wstrb(write_strobes),.req_rmask(read_mask),
            .rsp_valid(response),.rsp_ready(response_ready),.rsp_rdata(read_data),.rsp_error(error)
        );
        if(target<2)begin: ram
            cx55_sram #(.BASE_ADDR(32'h80000000+32'(target)*32'h8000),.SIM_MODEL(SRAM_SIM_MODEL)) memory (
                .clk(clk),.reset(system_reset),.req_valid(request),.req_ready(ready),
                .req_addr(address),.req_wdata(write_data),.req_write(write_access),.req_wstrb(write_strobes),
                .rsp_valid(response),.rsp_ready(response_ready),.rsp_rdata(read_data),.rsp_error(error)
            );
            wire unused_ram=&{1'b0,fetch_access,read_mask};
        end else if(target==3)begin: rom
            ecos_bootrom memory(.clk(clk),.reset(system_reset),.req_valid(request),.req_ready(ready),
                .req_addr(address),.req_write(write_access),.rsp_valid(response),.rsp_ready(response_ready),
                .rsp_rdata(read_data),.rsp_error(error));
            wire unused_rom=&{1'b0,fetch_access,read_mask,write_strobes,write_data};
        end else begin: apb
            rv32_peripherals peripherals (
                .reset_cause(reset_cause),.reset_cause_clear(reset_cause_clear),
                .wdg_reset_req(wdg_reset_req),.software_reset_req(software_reset_req),
                .clk(clk),.reset(system_reset),.req_valid(request),.req_ready(ready),
                .req_addr(address),.req_wdata(write_data),.req_write(write_access),.req_fetch(fetch_access),
                .req_wstrb(write_strobes),.req_rmask(read_mask),
                .rsp_valid(response),.rsp_ready(response_ready),.rsp_rdata(read_data),.rsp_error(error),
                .gpio_i(gpio_i),.gpio_o(gpio_o),.gpio_oe(gpio_oe),
                .uart_rx(uart_rx),.uart_tx(uart_tx),.uart_irq(uart_irq),.timer_irq(timer_irq),.software_irq(software_irq),
                .spi_cs_n(spi_cs_n),.spi_sck(spi_sck),.spi_mosi(spi_mosi),.spi_miso(spi_miso),
                .i2c_scl_i(i2c_scl_i),.i2c_sda_i(i2c_sda_i),
                .i2c_scl_release(i2c_scl_release),.i2c_sda_release(i2c_sda_release),.i2c_irq(i2c_irq),.external_irq(external_irq)
            );
        end
    end
endmodule
