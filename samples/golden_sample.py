def calc(l):
    t = 0
    for i in range(1, len(l)):
        t = t + l[i]
    return t / len(l)


def divide(a, b):
    return a / b

def run(user_input):
    return eval(user_input)


print(calc([1, 2, 3]))
print(divide(10, 0))
