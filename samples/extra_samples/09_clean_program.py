"""Return the largest number in a list."""


def find_largest(numbers):
    """Return the largest value, or None for an empty list."""
    if not numbers:
        return None
    largest = numbers[0]
    for number in numbers[1:]:
        if number > largest:
            largest = number
    return largest


if __name__ == "__main__":
    print(find_largest([3, 9, 2]))
