# _opcode's tables through opcode, and dis's description of instructions.
import _opcode
import opcode


def attempt(function, *args, **keywords):
    try:
        return function(*args, **keywords)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


for code in range(0, 270):
    row = [attempt(_opcode.stack_effect, code, argument, jump=jump) for argument in (0, 1, 2, 7, 300)
           for jump in (None, True, False)]
    print(code, row if "invalid" not in str(row[0]) else row[0], _opcode.is_valid(code), _opcode.has_arg(code),
          _opcode.has_const(code), _opcode.has_name(code), _opcode.has_jump(code), _opcode.has_free(code),
          _opcode.has_local(code), _opcode.has_exc(code))
print(_opcode.get_nb_ops(), _opcode.get_intrinsic1_descs(), _opcode.get_intrinsic2_descs())
print(_opcode.get_special_method_names(), _opcode.ENABLE_SPECIALIZATION, _opcode.get_specialization_stats())
for call in ((_opcode.stack_effect, "x"), (_opcode.stack_effect, 1, "x"), (_opcode.has_arg, 1000), (_opcode.is_valid, -1),
             (_opcode.stack_effect, 600), (_opcode.stack_effect, 10 ** 20), (_opcode.get_executor, 1, 0)):
    print(attempt(*call))
print(attempt(_opcode.stack_effect, 1, 1, jump=5), _opcode.stack_effect(1), _opcode.has_free.__doc__)
print(len(opcode.opname), len(opcode.opmap), opcode.cmp_op, opcode.HAVE_ARGUMENT, opcode.EXTENDED_ARG, opcode.hasconst)
