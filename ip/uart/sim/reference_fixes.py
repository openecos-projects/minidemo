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
    return text
