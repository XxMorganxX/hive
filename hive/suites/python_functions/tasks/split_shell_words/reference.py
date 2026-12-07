WHITESPACE = " \t\r\n"
# Inside double quotes a backslash escapes only these (POSIX Shell Command Language, 2.2.3).
DOUBLE_QUOTE_ESCAPABLE = "$`\"\\"


def split_shell_words(line: str) -> list[str] | None:
    words: list[str] = []
    current: list[str] = []
    in_word = False  # a word has started, even if it is still empty (as after '')
    index = 0
    while index < len(line):
        char = line[index]
        if char in WHITESPACE:
            if in_word:
                words.append("".join(current))
                current, in_word = [], False
            index += 1
        elif char == "\\":
            if index + 1 == len(line):
                return None
            if line[index + 1] != "\n":  # a backslash-newline is a line continuation: both vanish
                current.append(line[index + 1])
                in_word = True
            index += 2
        elif char == "'":
            end = line.find("'", index + 1)
            if end == -1:
                return None
            current.append(line[index + 1 : end])
            in_word = True
            index = end + 1
        elif char == '"':
            index += 1
            while True:
                if index == len(line):
                    return None
                char = line[index]
                if char == '"':
                    index += 1
                    break
                following = line[index + 1 : index + 2]
                if char == "\\" and following == "\n":
                    index += 2
                elif char == "\\" and following and following in DOUBLE_QUOTE_ESCAPABLE:
                    current.append(following)
                    index += 2
                else:
                    current.append(char)
                    index += 1
            in_word = True
        else:
            current.append(char)
            in_word = True
            index += 1
    if in_word:
        words.append("".join(current))
    return words
