from tool_definitions import read_file, write_file
import os


p = './测试文件.txt'

write_file(p, '这是一个测试文件')

content = read_file(p)
print(content)