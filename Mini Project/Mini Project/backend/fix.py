with open('main.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

out = []
state = 'normal'
for line in lines:
    if line.startswith('<<<<<<< HEAD'):
        state = 'skip'
    elif line.startswith('======='):
        state = 'keep'
    elif line.startswith('>>>>>>> 6d4ffd7'):
        state = 'normal'
    else:
        if state in ('normal', 'keep'):
            out.append(line)

with open('main.py', 'w', encoding='utf-8') as f:
    f.writelines(out)
