import opcode
print(len(opcode.opmap) > 100, opcode.opname[opcode.opmap["RETURN_VALUE"]], opcode.cmp_op, opcode.HAVE_ARGUMENT, opcode.EXTENDED_ARG)
