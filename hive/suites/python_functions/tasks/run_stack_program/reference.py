MAX_STEPS = 1000

ARITHMETIC = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
}


def run_stack_program(program: list[str]) -> list[int]:
    instructions = [line.split(" ", 1) for line in program]
    labels = {parts[1]: index for index, parts in enumerate(instructions) if parts[0] == "label"}
    stack: list[int] = []
    calls: list[int] = []
    output: list[int] = []
    position = 0
    steps = 0
    while position < len(instructions) and steps < MAX_STEPS:
        steps += 1
        opcode = instructions[position][0]
        argument = instructions[position][1] if len(instructions[position]) > 1 else ""
        position += 1
        if opcode == "push":
            stack.append(int(argument))
        elif opcode == "pop":
            stack.pop()
        elif opcode in ARITHMETIC:
            right = stack.pop()
            left = stack.pop()
            stack.append(ARITHMETIC[opcode](left, right))
        elif opcode == "dup":
            stack.append(stack[-1])
        elif opcode == "swap":
            stack[-1], stack[-2] = stack[-2], stack[-1]
        elif opcode == "print":
            output.append(stack[-1])
        elif opcode == "jmp":
            position = labels[argument]
        elif opcode == "jz":
            if stack.pop() == 0:
                position = labels[argument]
        elif opcode == "call":
            calls.append(position)
            position = labels[argument]
        elif opcode == "ret":
            if not calls:
                break
            position = calls.pop()
        elif opcode == "halt":
            break
    return output
