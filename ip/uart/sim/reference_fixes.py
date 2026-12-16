"""Explicit legacy FIFO bug corrections used as the equivalence reference.

These changes define the documented semantic exceptions. No timing optimization
or candidate implementation is imported into the reference.
"""
import re
def fix_fifo(text):
    text=text.replace('wire [fifo_pointer_w-1:0] top_plus_1 = top + 1\'b1;',
        "wire valid_pop=pop && (count!=0);\n"
        "wire valid_push=push && ((count<fifo_depth) || valid_pop);\n"
        "wire [fifo_pointer_w-1:0] top_plus_1 = top + 1'b1;")
    text,n=re.subn(r'\.we\s*\(push\)',r'.we(valid_push)',text);assert n==1
    text=text.replace('case ({push, pop})','case ({valid_push, valid_pop})')
    text=re.sub(r'if\(push\s*&\s*(?:~pop\s*&\s*)?\(count==fifo_depth\)\)',
                'if(push && !valid_push)',text)
    if 'reg\t[2:0]\tfifo' in text:
        text=text.replace("2'b11 : begin", "2'b11 : begin\n                fifo[bottom] <= 0;")
        # Receive overrun is sticky until acknowledged. A new drop wins.
        text=text.replace("if(fifo_reset | reset_status)", "if(fifo_reset || (reset_status && !(push && !valid_push)))")
    return text


def normalize_receiver(text):
    """Remove a dead NBA while preserving last-assignment-wins RTL behavior."""
    start=text.index('\tsr_rec_prepare:begin')
    end=text.index('\tsr_rec_bit :',start)
    block=text[start:end]
    block,count=re.subn(r"^\s*rcounter16\s*<=\s*(?:#1\s*)?4'b1110;\n",'',block,flags=re.M)
    assert count==1
    return text[:start]+block+text[end:]


def fix_receive_status(text):
    """Reference semantics: read errors once per head, retain unread events."""
    start = text.index('assign     lsr[7:0]')
    end = text.index(';', start) + 1
    text = text[:start] + text[end:]
    start = text.index('// lsr bit 1 (receiver overrun)')
    end = text.index('// lsr bit 5 (transmitter fifo is empty)')
    text = text[:start] + """
reg head_seen, fifo_error_seen;
reg [2:0] saved_errors;
reg saved_summary;
wire [2:0] report_flags = saved_errors | ({3{!head_seen}} & {lsr4,lsr3,lsr2});
wire report_any = saved_summary || lsr1 || (|report_flags) ||
                  (rf_error_bit && !fifo_error_seen);
assign lsr = {report_any,lsr6r,lsr5r,report_flags,lsr1,lsr0r};
always @(posedge clk or posedge wb_rst_i) begin
    if (wb_rst_i) begin
        head_seen <= 0; fifo_error_seen <= 0;
        saved_errors <= 0; saved_summary <= 0;
    end else begin
        head_seen <= !(rx_reset || rf_pop || rf_count==0);
        fifo_error_seen <= rf_error_bit && !rx_reset;
        if (lsr_mask || rx_reset) begin
            saved_errors <= 0; saved_summary <= 0;
        end else begin
            saved_errors <= report_flags; saved_summary <= report_any;
        end
    end
end
""" + text[end:]
    return text[:text.index('// lsr bit 7 (error in fifo)')] + text[text.index('// Frequency divider'):]
