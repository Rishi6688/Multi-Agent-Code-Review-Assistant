def total(nums):
    result = 0
    for i in range(1, len(nums)):
        result += nums[i]
    return result

print(total([5, 1, 2]))
