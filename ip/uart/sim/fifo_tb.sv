module fifo_tb #(parameter CASE=0);
    timeunit 1ns;timeprecision 1ps;
    reg clk=0,rst=1,push=0,pop=0,clear=0,status_clear=0;
    reg[10:0] data=0;
    wire[7:0] tx_data;wire[10:0] rx_data;
    wire[4:0] tx_count,rx_count;wire tx_over,rx_over,any_error;
    uart_opt_uart_tfifo tx(.clk,.wb_rst_i(rst),.push,.pop,.data_in(data[10:3]),.data_out(tx_data),.count(tx_count),.overrun(tx_over),.fifo_reset(clear),.reset_status(status_clear));
    uart_opt_uart_rfifo #(.fifo_width(11)) rx(.clk,.wb_rst_i(rst),.push,.pop,.data_in(data),.data_out(rx_data),.count(rx_count),.overrun(rx_over),.error_bit(any_error),.fifo_reset(clear),.reset_status(status_clear));
    always #5 clk=~clk;
    reg[10:0] queue[0:15];integer count=0;bit overflow=0,rx_overflow=0;
    integer operations=0,simultaneous=0,full_replace=0,empty_push_pop=0;
    task automatic step(input bit pu,po,input reg[10:0] d,input bit cl,sc);
        bit valid_pop,valid_push,err;
        @(negedge clk);push=pu;pop=po;data=d;clear=cl;status_clear=sc;
        valid_pop=po && count>0;valid_push=pu && (count<16 || valid_pop);
        @(posedge clk);
        if(count>0 && (rx_data!==queue[0] || tx_data!==queue[0][10:3]))$fatal(1,"FIFO_HEAD count=%0d rx=%h want=%h",count,rx_data,queue[0]);
        if(pu && po)begin simultaneous++;if(count==16)full_replace++;if(count==0)empty_push_pop++;end
        if(cl)begin count=0;overflow=0;rx_overflow=0;end
        else begin
            rx_overflow=(pu && !valid_push) || (rx_overflow && !sc);
            if(sc)overflow=0;else if(pu && !valid_push)overflow=1;
            if(valid_pop)begin for(int i=0;i<count-1;i++)queue[i]=queue[i+1];count--;end
            if(valid_push)begin queue[count]=d;count++;end
        end
        #0.002;err=0;for(int i=0;i<count;i++)err|=|queue[i][2:0];
        if(tx_count!==count || rx_count!==count)$fatal(1,"FIFO_COUNT tx=%0d rx=%0d expected=%0d",tx_count,rx_count,count);
        if(rx_over!==rx_overflow || tx_over!==overflow)$fatal(1,"FIFO_OVERFLOW");
        if(any_error!==err)$fatal(1,"FIFO_ERROR_FLAGS got=%b want=%b count=%0d",any_error,err,count);
        operations++;
    endtask
    initial begin
        repeat(3)@(negedge clk);rst=0;
        if(CASE==1)begin
            step(1,0,11'h007,0,0);step(1,1,11'h2a0,0,0);
            $display("FIFO_FOCUS_PASS");$finish;
        end
        step(1,1,11'h555,0,0);step(0,1,0,0,0);
        for(int i=0;i<16;i++)step(1,0,11'(i*23),0,0);
        step(1,0,11'h7ff,0,1);step(1,1,11'h400,0,1);
        for(int i=0;i<16;i++)step(0,1,0,0,0);
        step(1,0,11'h007,0,0);step(1,1,11'h2a0,0,0);step(0,1,0,0,0);
        for(int i=0;i<5000;i++)step(1'($urandom),1'($urandom),11'($urandom),i%149==0,i%61==0);
        $display("FIFO_PASS operations=%0d simultaneous=%0d full_replace=%0d empty_push_pop=%0d",operations,simultaneous,full_replace,empty_push_pop);$finish;
    end
endmodule
