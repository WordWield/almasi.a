# ==============================================================================
# COMPILER
# ==============================================================================
# PURPOSE:
# Observe native Python computation without executing its operations.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Symbolic operand, effect and control dependencies.
# Delegates: Bytecode decoding to Python and use of facts to callers.
# ==============================================================================

import dis
import sys
from collections import defaultdict
from types import CodeType

from almasi import a


class Compiler(a.Module):

	_VERSION               = (3, 11)  # Native instruction protocol supported by the analyzer.
	_MAX_DEPENDENCY_VISITS = 10000    # Bound the total traversal of symbolic paths.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Transform operand dependencies and record effects without executing an instruction.
	# ----------------------------------------------------------------------
	@classmethod
	def _apply_instruction(cls, owner, instruction, stack, bindings, effects, roots):
		op, arg   = instruction.opname, instruction.arg
		value     = None
		is_effect = False

		if op == 'LOAD_FAST':
			value = bindings.get(arg, ('input:' + str(arg),))
		elif op == 'STORE_FAST':
			bindings[arg] = stack.pop()
		elif op == 'LOAD_DEREF':
			kind = 'cell' if instruction.argval in owner.co_cellvars else 'free'
			value = (kind + '-read:' + str(arg),)
			is_effect = True
		elif op == 'LOAD_CONST':
			value = (('constant', arg),)
		elif op == 'LOAD_GLOBAL':
			if arg & 1:
				stack.append(('call-marker',))

			value = ('global:' + instruction.argval,)
			is_effect = True
		elif op == 'PUSH_NULL':
			stack.append(('call-marker',))
		elif op in ('LOAD_ATTR', 'LOAD_METHOD'):
			value = ('attribute:' + instruction.argval, stack.pop())
			is_effect = True

			if op == 'LOAD_METHOD':
				stack.append(('call-marker',))
		elif op in ('BINARY_OP', 'COMPARE_OP', 'BINARY_SUBSCR', 'IS_OP'):
			right, left = stack.pop(), stack.pop()

			if op == 'IS_OP':
				label = 'is-not' if arg else 'is'
			else:
				label = op + ':' + instruction.argrepr
				is_effect = True

			value = (label, left, right)
		elif op == 'UNARY_NOT':
			value = ('not', stack.pop())
			is_effect = True
		elif op in ('BUILD_LIST', 'BUILD_TUPLE'):
			operands = [stack.pop() for _ in range(arg)]
			value = (op, *reversed(operands))
			is_effect = op == 'BUILD_LIST'
		elif op == 'CALL':
			arguments = [stack.pop() for _ in range(arg)]
			callee = stack.pop()
			if stack.pop() == ('call-marker',):
				value     = ('call', callee, *reversed(arguments))
				is_effect = True
			else:
				raise AssertionError(('Unsupported call protocol', owner.co_name, instruction.offset))
		elif op == 'STORE_ATTR':
			receiver, operand = stack.pop(), stack.pop()
			effects = (*effects, ('store-attribute:' + instruction.argval, receiver, operand))
		elif op == 'POP_TOP':
			stack.pop()
		elif op == 'COPY':
			stack.append(stack[-arg])
		elif op == 'SWAP':
			stack[-1], stack[-arg] = stack[-arg], stack[-1]
		elif op not in ('RESUME', 'NOP', 'EXTENDED_ARG', 'PRECALL'):
			raise AssertionError((owner.co_name, instruction.offset, op))

		if value is not None:
			stack.append(value)
			roots[instruction.offset].add(value)

			if is_effect:
				effects = (*effects, value)

		return effects

	# Derive control successors or record a terminal path, preserving branch order.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_successors(cls, owner, instruction, offsets, state, paths, roots):
		index, stack, bindings, guards, effects, visited = state
		op, arg    = instruction.opname, instruction.arg
		successors = []

		if op == 'JUMP_FORWARD':
			successors.append((offsets[instruction.argval], stack, bindings, guards, effects, visited))
		elif op.startswith('POP_JUMP_FORWARD_IF_'):
			condition = stack.pop()

			if op.endswith('_NONE'):
				condition = ('is', condition, (('constant', None),))
				jump_truth = not op.endswith('_NOT_NONE')
			else:
				if op.endswith(('_TRUE', '_FALSE')):
					jump_truth = op.endswith('_TRUE')

					if condition[0] not in ('is', 'is-not', 'not'):
						effects = (*effects, ('truth', condition))
				else:
					raise AssertionError(op)

			root = condition

			if condition[0] == 'is-not':
				condition = ('is', *condition[1:])
				jump_truth = not jump_truth

			roots[instruction.offset].add(root)
			for target, truth in ((offsets[instruction.argval], jump_truth), (index + 1, not jump_truth)):
				guard = ('true' if truth else 'false', condition)
				successors.append((target, stack.copy(), bindings.copy(), (*guards, guard), effects, visited))
		elif op in ('RETURN_VALUE', 'RAISE_VARARGS'):
			if op == 'RETURN_VALUE' or arg == 1:
				result = stack.pop()
				if not stack:
					terminal = 'return' if op == 'RETURN_VALUE' else 'raise'
					paths.append(('path', ('guards', *guards), ('effects', *effects), (terminal, result)))
					roots[instruction.offset].add((terminal, result))
				else:
					raise AssertionError(('Nonempty terminal stack', owner.co_name, instruction.offset))
			else:
				raise AssertionError((owner.co_name, instruction.offset, op, arg))
		else:
			effects = cls._apply_instruction(owner, instruction, stack, bindings, effects, roots)
			successors.append((index + 1, stack, bindings, guards, effects, visited))

		return successors

	# Traverse the admitted region, retaining each distinct symbolic execution path.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_paths(cls, owner, instructions, offsets, allowed, is_selected):
		pending = [(min(allowed), [], {}, (), (), ())]
		paths   = []
		roots   = defaultdict(set)
		visits  = 0
		reached = set()

		while pending:
			index, stack, bindings, guards, effects, visited = pending.pop()

			if index not in allowed:
				if not stack:
					outputs = tuple(('binding:' + str(slot), value) for slot, value in sorted(bindings.items()))
					paths.append(('path', ('guards', *guards), ('effects', *effects), ('region-exit', *outputs)))
				else:
					raise AssertionError((owner.co_name, index, stack))
			else:
				if index not in visited:
					reached.add(index)
					visits += 1
					if visits <= cls._MAX_DEPENDENCY_VISITS:
						state = (index, stack, bindings, guards, effects, (*visited, index))
						pending.extend(cls._get_successors(owner, instructions[index], offsets, state, paths, roots))
					else:
						raise AssertionError(owner.co_name)
				else:
					raise AssertionError(('cyclic region', owner.co_name, index))

		if paths and (not is_selected or reached == allowed):
			result = tuple(sorted(paths, key=repr)), roots
		else:
			raise AssertionError(('Incomplete region traversal', owner.co_name))

		return result

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Derive dependency paths and instruction roots for a bounded native region.
	# ----------------------------------------------------------------------
	@classmethod
	def get_dependencies(
		cls,
		code    : CodeType,                # Native compiled Python implementation.
		offsets : set[int] | None = None   # Selected instruction offsets; None means all.
	):
		if sys.implementation.name == 'cpython' and sys.version_info[:2] == cls._VERSION:
			if type(code) is CodeType and not code.co_exceptiontable:
				instructions = list(dis.get_instructions(code, adaptive=False))
				indices      = {instruction.offset: index for index, instruction in enumerate(instructions)}
				allowed      = set(indices.values()) if offsets is None else {indices[item] for item in offsets}

				if allowed:
					result = cls._get_paths(code, instructions, indices, allowed, offsets is not None)
				else:
					raise ValueError('Empty instruction region')
			else:
				raise ValueError('Unsupported native code region')
		else:
			raise ValueError('Compiler requires CPython 3.11')

		return result
