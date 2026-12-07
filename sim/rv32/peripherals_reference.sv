// Verification reference: unsegmented 64-bit mtime and peripheral bus semantics.
// Copied from development revision 367e465; never included in synthesis filelists.
module rv32_peripherals (
    input logic clk, reset,
    input wire [2:0] reset_cause,
    output wire wdg_reset_req,software_reset_req,
    output wire [2:0] reset_cause_clear,
    input logic req_valid,
    output logic req_ready,
    input logic [31:0] req_addr,req_wdata,
    input logic req_write,req_fetch,
    input logic [3:0] req_wstrb,req_rmask,
    output logic rsp_valid,
    input logic rsp_ready,
    output logic [31:0] rsp_rdata,
    output logic rsp_error,
    input logic [7:0] gpio_i,
    output wire [7:0] gpio_o,gpio_oe,
    input logic uart_rx,
    output logic uart_tx,uart_irq,timer_irq,software_irq,
    output logic spi_cs_n,spi_sck,spi_mosi,
    input logic spi_miso,
    input logic i2c_scl_i,i2c_sda_i,
    output logic i2c_scl_release,i2c_sda_release,i2c_irq,external_irq
);
    typedef enum logic [1:0] {IDLE,SETUP,ACCESS,RESPONSE} state_t;
    state_t state;
    logic [31:0] address,write_data;
    logic [3:0] strobes;
    logic write_access,uart_select,flash_select,timer_select,i2c_select,plic_select,gpio_select,gptimer_select,pwm_select,wdg_select,reset_select;
    logic [63:0] mtime,mtimecmp;
    logic msip;
    wire [3:0] enables=req_write ? req_wstrb : req_rmask;
    logic [1:0] lane;
    always_comb begin
        case(enables)
            4'b0010:lane=1;
            4'b0100:lane=2;
            4'b1000:lane=3;
            default:lane=0;
        endcase
    end
    wire byte_access=enables==1 || enables==2 || enables==4 || enables==8;
    wire uart_request=!req_fetch && req_addr[31:3]==29'h02000000 && byte_access;
    // Aligned 32-bit accesses only; preserve the IP's 64-byte register aliases.
    wire i2c_request=!req_fetch && req_addr[31:6]==26'h0400040 &&
                     req_addr[1:0]==0 && enables==4'hf;
    wire plic_request=!req_fetch && req_addr[31:26]==6'h03 && req_addr[1:0]==0 && enables==4'hf;
    wire gpio_request=!req_fetch && req_addr[31:6]==26'h0400080 && req_addr[1:0]==0 && enables==4'hf;
    wire gptimer_request=!req_fetch && req_addr[31:6]==26'h04000c0 && req_addr[1:0]==0 && enables==4'hf;
    wire pwm_request=!req_fetch && req_addr[31:6]==26'h0400100 && req_addr[1:0]==0 && enables==4'hf;
    wire wdg_request=!req_fetch && req_addr[31:6]==26'h0400140 && req_addr[1:0]==0 && enables==4'hf;
    wire reset_request=!req_fetch && req_addr[31:6]==26'h0400180 && req_addr[1:0]==0 && enables==4'hf;
    wire flash_request=req_addr[31:24]==8'h30 && !req_write;
    wire timer_request=!req_fetch && req_addr[31:12]==20'h02000 && enables==4'hf &&
                       (req_addr[11:0]==0 || req_addr[11:0]==4 || req_addr[11:0]==8 ||
                        req_addr[11:0]==12 || req_addr[11:0]==16);
    wire active=state==SETUP || state==ACCESS;
    wire penable=state==ACCESS;
    wire uart_ready,flash_ready,flash_error,unused_flash_irq,i2c_ready,i2c_error;
    wire unused_i2c_scl,unused_i2c_sda;
    wire [31:0] uart_data,flash_data,i2c_data,plic_data;
    wire plic_ready,plic_error,gpio_ready,gpio_error,gpio_irq;
    wire [31:0] gpio_data,gptimer_data;
    wire gptimer_ready,gptimer_error,gptimer_irq;
    wire pwm_ready,pwm_error,pwm_irq;wire [31:0] pwm_data;wire [3:0] pwm_out;
    wire wdg_ready,wdg_error;wire [31:0] wdg_data;
    wire reset_error=(address[5:2]>2) || (write_access && (address[5:2]==2 || (address[5:2]==1 && write_data!=32'h52535421)));
    assign software_reset_req=!reset && state==ACCESS && reset_select && write_access && address[5:2]==1 && !reset_error;
    assign reset_cause_clear=(!reset && state==ACCESS && reset_select && write_access && address[5:2]==0) ? write_data[2:0] : 3'b0;
    wire [31:0] reset_data=address[5:2]==0 ? {29'b0,reset_cause} : (address[5:2]==2 ? 32'h52535401 : 0);
    wire [7:0] unused_gpio_alt;
    wire [1:0] flash_cs;
    wire unused_cs=flash_cs[1];
    assign spi_cs_n=flash_cs[0];
    assign req_ready=!reset && state==IDLE;
    assign rsp_valid=!reset && state==RESPONSE;
    assign timer_irq=mtime>=mtimecmp;
    assign software_irq=msip;
    uart_opt_uart_apb_irq uart (
        .clk(clk),.resetn(!reset),.psel(active && uart_select),.penable(penable),
        .pwrite(write_access),.paddr(address),.pwdata(write_data),.pready(uart_ready),
        .prdata(uart_data),.uart_rx(uart_rx),.uart_tx(uart_tx),.irq(uart_irq)
    );
    spi_flash #(.flash_addr_start(32'h30000000),.flash_addr_end(32'h30ffffff),.spi_cs_num(2)) flash (
        .pclk(clk),.presetn(!reset),.paddr(address),.psel(active && flash_select),
        .penable(penable),.pwrite(write_access),.pwdata(write_data),.pwstrb(strobes),
        .pready(flash_ready),.prdata(flash_data),.pslverr(flash_error),
        .spi_clk(spi_sck),.spi_cs(flash_cs),.spi_mosi(spi_mosi),.spi_miso(spi_miso),
        .spi_irq_out(unused_flash_irq)
    );
    ecos_i2c i2c (
        .apb4_pclk(clk),.apb4_presetn(!reset),.apb4_paddr(address),
        .apb4_pwdata(write_data),.apb4_pstrb(strobes),.apb4_pprot(3'b000),
        .apb4_psel(active && i2c_select),.apb4_penable(penable),.apb4_pwrite(write_access),
        .apb4_pready(i2c_ready),.apb4_prdata(i2c_data),.apb4_pslverr(i2c_error),
        .i2c_scl_i(i2c_scl_i),.i2c_sda_i(i2c_sda_i),
        .i2c_scl_o(unused_i2c_scl),.i2c_sda_o(unused_i2c_sda),
        .i2c_scl_dir_o(i2c_scl_release),.i2c_sda_dir_o(i2c_sda_release),.i2c_irq_o(i2c_irq)
    );
    ecos_gpio #(.WIDTH(8),.OPT(4),.IOFCFG_RESET_VAL(8'b0)) gpio (
        .clk(clk),.resetn(!reset),.psel(active && gpio_select),.penable(penable),
        .pwrite(write_access),.paddr(address),.pwdata(write_data),.pstrb(strobes),
        .gpio_i(gpio_i),.gpio_o(gpio_o),.gpio_oe(gpio_oe),.alt_i(unused_gpio_alt),
        .alt0_o({7'b0,uart_tx}),.alt0_oe(8'b1),.alt1_o({3'b0,pwm_out,timer_irq}),.alt1_oe(8'h1f),
        .pready(gpio_ready),.pslverr(gpio_error),.prdata(gpio_data),.irq_o(gpio_irq)
    );
    ecos_timer gptimer (
        .clk(clk),.resetn(!reset),.psel(active && gptimer_select),.penable(penable),
        .pwrite(write_access),.paddr(address),.pwdata(write_data),.pstrb(strobes),
        .exclk_i(unused_gpio_alt[6]),.cap_i(unused_gpio_alt[7]),
        .prdata(gptimer_data),.pready(gptimer_ready),.pslverr(gptimer_error),.irq_o(gptimer_irq)
    );
    ecos_pwm pwm (
        .clk(clk),.resetn(!reset),.psel(active && pwm_select),.penable(penable),
        .pwrite(write_access),.paddr(address),.pwdata(write_data),.pstrb(strobes),
        .prdata(pwm_data),.pready(pwm_ready),.pslverr(pwm_error),.irq_o(pwm_irq),.pwm_o(pwm_out)
    );
    ecos_wdg wdg (
        .clk(clk),.resetn(!reset),.psel(active && wdg_select),.penable(penable),
        .pwrite(write_access),.paddr(address),.pwdata(write_data),.pstrb(strobes),
        .rtc_i(unused_gpio_alt[5]),.prdata(wdg_data),.pready(wdg_ready),.pslverr(wdg_error),.reset_req(wdg_reset_req)
    );
    wire plic_irq;
    // Registered notification bounds the peripheral -> CPU timing path.
    // Claim remains current; a delayed notification may legitimately claim zero.
    always @(posedge clk or posedge reset)
        if (reset) external_irq <= 1'b0;
        else external_irq <= plic_irq;
    ecos_plic plic (
        .clk(clk),.resetn(!reset),.psel(active && plic_select),.penable(penable),
        .pwrite(write_access),.paddr({6'b0,address[25:0]}),.pwdata(write_data),.pstrb(strobes),
        .irq_i({26'b0,pwm_irq,gptimer_irq,gpio_irq,i2c_irq,uart_irq,1'b0}),.pready(plic_ready),.pslverr(plic_error),
        .prdata(plic_data),.irq_o(plic_irq)
    );
    always_ff @(posedge clk) begin
        if(reset) begin
            state<=IDLE;address<=0;write_data<=0;strobes<=0;write_access<=0;
            uart_select<=0;flash_select<=0;timer_select<=0;i2c_select<=0;plic_select<=0;gpio_select<=0;gptimer_select<=0;pwm_select<=0;wdg_select<=0;reset_select<=0;rsp_rdata<=0;rsp_error<=0;
            mtime<=0;mtimecmp<=64'hffffffffffffffff;msip<=0;
        end else begin
            mtime<=mtime+1;
            case(state)
                IDLE:if(req_valid)begin
                    address<=uart_request ? {req_addr[31:2],lane} : req_addr;
                    write_data<=req_wdata;write_access<=req_write;strobes<=req_wstrb;
                    uart_select<=uart_request;flash_select<=flash_request;timer_select<=timer_request;i2c_select<=i2c_request;plic_select<=plic_request;gpio_select<=gpio_request;gptimer_select<=gptimer_request;pwm_select<=pwm_request;wdg_select<=wdg_request;reset_select<=reset_request;
                    rsp_error<=0;
                    if(uart_request || flash_request || timer_request || i2c_request || plic_request || gpio_request || gptimer_request || pwm_request || wdg_request || reset_request)state<=SETUP;
                    else begin state<=RESPONSE;rsp_error<=1;rsp_rdata<=0;end
                end
                SETUP:state<=ACCESS;
                ACCESS:if((uart_select && uart_ready) || (flash_select && flash_ready) || timer_select || (i2c_select && i2c_ready) || (plic_select && plic_ready) || (gpio_select && gpio_ready) || (gptimer_select && gptimer_ready) || (pwm_select && pwm_ready) || (wdg_select && wdg_ready) || reset_select)begin
                    state<=RESPONSE;
                    rsp_rdata<=reset_select ? reset_data : wdg_select ? wdg_data : pwm_select ? pwm_data : gptimer_select ? gptimer_data : uart_select ? uart_data : (gpio_select ? gpio_data : (plic_select ? plic_data : (i2c_select ? i2c_data : flash_data)));
                    rsp_error<=(flash_select && flash_error) || (i2c_select && i2c_error) || (plic_select && plic_error) || (gpio_select && gpio_error) || (gptimer_select && gptimer_error) || (pwm_select && pwm_error) || (wdg_select && wdg_error) || (reset_select && reset_error);
                    if(timer_select)begin
                        case(address[4:2])
                            0:begin rsp_rdata<=mtime[31:0];if(write_access)mtime[31:0]<=write_data;end
                            1:begin rsp_rdata<=mtime[63:32];if(write_access)mtime[63:32]<=write_data;end
                            2:begin rsp_rdata<=mtimecmp[31:0];if(write_access)mtimecmp[31:0]<=write_data;end
                            3:begin rsp_rdata<=mtimecmp[63:32];if(write_access)mtimecmp[63:32]<=write_data;end
                            4:begin rsp_rdata<={31'b0,msip};if(write_access)msip<=write_data[0];end
                            default:rsp_rdata<=0;
                        endcase
                    end
                end
                RESPONSE:if(rsp_ready)state<=IDLE;
                default:state<=IDLE;
            endcase
        end
    end
endmodule
