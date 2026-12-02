// Noninterference: changing every unused MISO sample cannot change any output.
// Two actual RTL instances receive identical arbitrary controls and reset.
module sampling;
    reg pclk=0;
    always @($global_clock)pclk<=!pclk;
    reg [3:0] startup=0;
    always @($global_clock)if(startup<15)startup<=startup+1'b1;
    (* anyseq *) reg reset_request,psel,penable,pwrite,first_miso,other_miso;
    (* anyseq *) reg [31:0] paddr,pwdata;
    (* anyseq *) reg [3:0] pwstrb;
    wire presetn=startup>=4 && !reset_request;
    wire [112:0] shared_a,shared_b;
    wire use_a,use_b,raw_a,raw_b,fall_a,fall_b;
    wire [38:0] output_a,output_b;
    wire second_miso=use_a ? first_miso : other_miso;
    spi_flash a(.pclk,.presetn,.paddr,.psel,.penable,.pwrite,.pwdata,.pwstrb,
        .pready(output_a[32]),.prdata(output_a[31:0]),.pslverr(output_a[33]),
        .spi_clk(output_a[34]),.spi_mosi(output_a[35]),.spi_cs(output_a[37:36]),
        .spi_irq_out(output_a[38]),.spi_miso(first_miso),
        .observe_shared(shared_a),.observe_use(use_a),.observe_raw(raw_a),.observe_fall(fall_a));
    spi_flash b(.pclk,.presetn,.paddr,.psel,.penable,.pwrite,.pwdata,.pwstrb,
        .pready(output_b[32]),.prdata(output_b[31:0]),.pslverr(output_b[33]),
        .spi_clk(output_b[34]),.spi_mosi(output_b[35]),.spi_cs(output_b[37:36]),
        .spi_irq_out(output_b[38]),.spi_miso(second_miso),
        .observe_shared(shared_b),.observe_use(use_b),.observe_raw(raw_b),.observe_fall(fall_b));
    // The counter records complete SYS cycles since the previous SCK fall.
    // At the consumed capture edge, one intervening SYS falling edge has
    // elapsed: age>=1 means the preceding SCK fall is >=2 SYS periods old.
    reg [1:0] fall_age=3;
    reg sampled_use=0,discarded=0;
    always @(negedge pclk)begin
        if(fall_a)fall_age<=0;
        else if(fall_age!=3)fall_age<=fall_age+1'b1;
        if(startup>=10 && use_a)begin
            assert(fall_a);
            assert(fall_age>=1);
        end
        sampled_use<=use_a;
        if(!use_a && first_miso!=other_miso)discarded<=1;
    end
    always @(posedge pclk)if(startup>=10)begin
        if(use_a)begin
            assert(sampled_use);
            assert(raw_a==raw_b);
        end
        cover(psel && penable && output_a[32]);
        cover(discarded && psel && penable && output_a[32]);
    end
    always @($global_clock)if(startup>=10)begin
        assert(shared_a==shared_b);
        assert(output_a==output_b);
        assert(use_a==use_b);
    end
endmodule
