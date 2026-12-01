// Native CPU pulse requests -> APB setup/access cycles. No MemBridge or AXI.
// Isolated evaluation: optimized UART + general SPI Flash, CSR 0x10000100.
module minidemo (
    input  logic clk,
    input  logic reset,
    input  logic uart_rx,
    output logic uart_tx,
    output logic spi_cs_n,
    output logic spi_sck,
    output logic spi_mosi,
    input  logic spi_miso,
    output logic fault
);
    logic ifu_req, ifu_resp, lsu_req, lsu_resp, lsu_wen;
    logic [31:0] ifu_addr, ifu_rdata, lsu_addr, lsu_rdata, lsu_wdata;
    logic [3:0] lsu_wmask;
    logic [1:0] lsu_size;

    ysyx_25010028 cpu (
        .clock(clk), .reset(reset),
        .io_ifu_reqValid(ifu_req), .io_ifu_addr(ifu_addr),
        .io_ifu_respValid(ifu_resp), .io_ifu_rdata(ifu_rdata),
        .io_lsu_reqValid(lsu_req), .io_lsu_addr(lsu_addr),
        .io_lsu_size(lsu_size), .io_lsu_wen(lsu_wen),
        .io_lsu_wdata(lsu_wdata), .io_lsu_wmask(lsu_wmask),
        .io_lsu_respValid(lsu_resp), .io_lsu_rdata(lsu_rdata)
    );

    typedef enum logic [1:0] {IDLE, SETUP, ACCESS} state_t;
    state_t state;
    logic owner_lsu, target_uart;
    logic [31:0] paddr, pwdata;
    logic [3:0] pstrb;
    logic pwrite;
    wire penable = state == ACCESS;
    wire uart_psel = state != IDLE && target_uart;
    wire flash_psel = state != IDLE && !target_uart;
    wire ifu_flash = ifu_addr[31:24] == 8'h30;
    wire lsu_flash = lsu_addr[31:24] == 8'h30;
    wire lsu_uart = lsu_addr[31:3] == 29'h0200_0000;
    wire lsu_flash_csr = lsu_addr[31:8] == 24'h100001;
    wire lsu_valid = (lsu_flash_csr && lsu_size == 2 && lsu_addr[1:0] == 0) || (lsu_flash && !lsu_wen &&
                      (lsu_size == 0 || (lsu_size == 2 && lsu_addr[1:0] == 0))) ||
                     (lsu_uart && lsu_size == 0 &&
                      (!lsu_wen || lsu_wmask == (4'b0001 << lsu_addr[1:0])));
    logic [31:0] uart_rdata, flash_rdata;
    logic uart_ready, flash_ready, uart_error, flash_error, flash_irq;
    logic [1:0] flash_cs;
    wire pready = target_uart ? uart_ready : flash_ready;
    wire pslverr = target_uart ? uart_error : flash_error;
    wire [31:0] prdata = target_uart ? uart_rdata : flash_rdata;
    assign spi_cs_n = flash_cs[0];

`ifdef OPTIMIZED_UART
    uart_opt_uart_apb uart (
`else
    uart_apb uart (
`endif
        .resetn(!reset), .clk(clk),
        .in_psel(uart_psel), .in_penable(penable), .in_pprot(3'b0),
        .in_pready(uart_ready), .in_pslverr(uart_error),
        .in_paddr(paddr), .in_pwrite(pwrite), .in_prdata(uart_rdata),
        .in_pwdata(pwdata), .in_pstrb(pstrb),
        .uart_rx(uart_rx), .uart_tx(uart_tx)
    );

    spi_flash_ip #(
        .FLASH_BASE(32'h3000_0000), .FLASH_BYTES(32'h0100_0000),
        .CSR_BASE(32'h1000_0100), .CS_COUNT(2)
    ) flash_controller (
        .pclk(clk), .presetn(!reset), .paddr(paddr),
        .psel(flash_psel), .penable(penable), .pwrite(pwrite),
        .pwdata(pwdata), .pstrb(pstrb),
        .pready(flash_ready), .prdata(flash_rdata), .pslverr(flash_error),
        .spi_sck(spi_sck), .spi_cs_n(flash_cs),
        .spi_mosi(spi_mosi), .spi_miso(spi_miso), .irq(flash_irq)
    );

    always_ff @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            owner_lsu <= 0;
            target_uart <= 0;
            paddr <= 0;
            pwdata <= 0;
            pstrb <= 0;
            pwrite <= 0;
            ifu_resp <= 0;
            lsu_resp <= 0;
            ifu_rdata <= 0;
            lsu_rdata <= 0;
            fault <= 0;
        end else begin
            ifu_resp <= 0;
            lsu_resp <= 0;
            case (state)
                IDLE: begin
                    if (lsu_req && lsu_valid) begin
                        owner_lsu <= 1;
                        target_uart <= lsu_uart;
                        paddr <= lsu_uart ? lsu_addr : {lsu_addr[31:2], 2'b00};
                        pwrite <= lsu_wen;
                        pwdata <= lsu_wdata;
                        pstrb <= lsu_wmask;
                        state <= SETUP;
                    end else if (ifu_req && ifu_flash && ifu_addr[1:0] == 0) begin
                        owner_lsu <= 0;
                        target_uart <= 0;
                        paddr <= ifu_addr;
                        pwrite <= 0;
                        pwdata <= 0;
                        pstrb <= 0;
                        state <= SETUP;
                    end
                end
                SETUP: state <= ACCESS;
                ACCESS: if (pready) begin
                    state <= IDLE;
                    if (pslverr) begin
                        fault <= 1;
                    end else if (owner_lsu) begin
                        lsu_rdata <= prdata;
                        lsu_resp <= 1;
                    end else begin
                        // Preserve the instruction throughout an LSU operation.
                        ifu_rdata <= prdata;
                        ifu_resp <= 1;
                    end
                end
                default: state <= IDLE;
            endcase
            if ((ifu_req && (!ifu_flash || ifu_addr[1:0] != 0)) ||
                (lsu_req && !lsu_valid) || (ifu_req && lsu_req) ||
                (state != IDLE && (ifu_req || lsu_req)))
                fault <= 1;
        end
    end
endmodule
