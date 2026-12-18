def read_number(text):
    try:
        return int(text)
    except:
        return 0

print(read_number("abc"))
