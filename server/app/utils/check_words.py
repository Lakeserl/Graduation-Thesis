import json
with open('data/Dataset_Processed_v2/label_map.json', 'r', encoding='utf-8') as f:
    label_map = json.load(f)

# Sort theo label_id
sorted_labels = sorted(label_map.items(), key=lambda x: x[1])

print(f'Total classes: {len(sorted_labels)}')
print()
for word, idx in sorted_labels:
    if word != 'background':
        print(f'  {idx:3d}: {word}')
print()
print(f'  489: background')