"""Trace mapped DC cell cones for the DP functional area experiment."""

import csv
import re


def boolean_ast(expression):
    tokens = re.findall(r'[A-Za-z_][A-Za-z_0-9]*|[01]|[!()+^]', expression)
    position = 0

    def atom():
        nonlocal position
        token = tokens[position]
        position += 1
        if token == '!':
            return ('not', atom())
        if token == '(':
            value = union()
            assert tokens[position] == ')'
            position += 1
            return value
        return ('pin', token)

    def conjunction():
        value = atom()
        while position < len(tokens) and tokens[position] not in (')', '+', '^'):
            value = ('and', value, atom())
        return value

    def exclusive():
        nonlocal position
        value = conjunction()
        while position < len(tokens) and tokens[position] == '^':
            position += 1
            value = ('xor', value, conjunction())
        return value

    def union():
        nonlocal position
        value = exclusive()
        while position < len(tokens) and tokens[position] == '+':
            position += 1
            value = ('or', value, exclusive())
        return value

    result = union()
    assert position == len(tokens), expression
    return result


def load_library(path):
    result = {}
    with path.open() as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            entry = result.setdefault(row['reference'], {})
            function = boolean_ast(row['function']) if row['function'] else None
            value = (row['direction'], function)
            if row['pin'] in entry:
                assert entry[row['pin']] == value
            entry[row['pin']] = value
    return result


class Graph:
    def __init__(self, body, library):
        self.nodes = {}
        self.children = {}
        # Only one-bit leaf port connections; non-leaf concatenations stay opaque.
        for match in re.finditer(r'\b(\w+)\s+(\w+)\s*\((.*?)\);', body, re.S):
            ref, name, connections = match.groups()
            pins = {port: re.sub(r'\s+', '', net)
                    for port, net in re.findall(r'\.(\w+)\s*\((.*?)\)', connections, re.S)}
            if ref not in library:
                self.children[name] = (ref, pins)
                continue
            for pin, (direction, ast) in library[ref].items():
                if direction == 'out' and pin in pins and pins[pin]:
                    if ast is None:
                        raise ValueError('No combinational function')
                    net = pins[pin]
                    if net in self.nodes:
                        raise ValueError('Multiple drivers: ' + net)
                    self.nodes[net] = (name, ast, pins)
        self.inputs = {}
        for _, width, names in re.findall(r'\b(input|output|wire)\s*(\[[^]]+\])?\s*([^;]+);', body):
            for name in names.split(','):
                name = name.strip()
                bounds = list(map(int, re.findall(r'\d+', width))) if width else []
                bits = [f'{name}[{i}]' for i in range(min(bounds), max(bounds)+1)] if bounds else [name]
                self.inputs[name] = bits

    def cone(self, targets, stops=()):
        stops = set(stops)
        seen = set()
        cells = set()

        def visit(net):
            if net in stops or net in seen or net not in self.nodes:
                return
            seen.add(net)
            name, ast, pins = self.nodes[net]
            cells.add(name)

            def inputs(node):
                if node[0] == 'pin':
                    if node[1] in pins:
                        visit(pins[node[1]])
                else:
                    for child in node[1:]:
                        inputs(child)

            inputs(ast)

        for target in targets:
            visit(target)
        return cells
