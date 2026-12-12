"""64-Maze Blitz solver: fewest steps from S to E for each maze in a batch.

Two bidirectional breadth-first searches, picked per maze by how open the
grid is:

- Open grids run on bitsets: the whole grid is one Python int (one bit per
  cell), so expanding a BFS layer is a handful of C-speed shifts and ANDs
  no matter how wide the frontier is.
- Corridor grids (perfect/serpentine mazes, where answers run to thousands
  of steps and frontiers stay a few cells wide) run cell by cell over a
  flat wall-padded bytearray, so the work tracks the cells actually visited
  instead of the grid size times the path length.

Both searches expand one full layer at a time, always from the side whose
frontier is smaller, and stop when a fresh layer reaches a cell the other
side has visited; the two layer counters then sum to the exact distance.
A side whose frontier empties proves E unreachable (-1) -- which is also
what makes a walled-in S or E cheap: that side dies after a few layers.
"""

import os

# Byte translation for the bitset build: '#' -> '0', every other byte that
# can appear in a maze row ('.', 'S', 'E') -> '1', so int(row, 2) reads the
# row as a bitmask. Its bit_count doubles as the exact open-cell count the
# solver choice needs when the sample is not decisive.
_TO_BITS = bytes(48 if byte == 35 else 49 for byte in range(256))

# At or above this share of open cells (percent) the bitset search wins;
# below it the cell search does. Perfect/serpentine corridors sit near
# 50% open, braided mazes (loops, short answers) near 53%, everything
# opener above that.
_BITSET_MIN_OPEN_PCT = 52

# First/last column masks per (rows, cols), reused across a batch.
_EDGE_MASKS = {}


def _edge_masks(rows, cols):
    masks = _EDGE_MASKS.get((rows, cols))
    if masks is None:
        # Bit position of cell i is rows*cols-1-i (first cell is the most
        # significant bit). Last-column cells sit at positions 0, cols,
        # 2*cols, ...; first-column cells cols-1 higher.
        last_col = ((1 << (rows * cols)) - 1) // ((1 << cols) - 1)
        masks = (~(last_col << (cols - 1)), ~last_col)
        _EDGE_MASKS[(rows, cols)] = masks
    return masks


def _solve_bitset(joined, open_mask, rows, cols):
    cells = rows * cols
    not_first_col, not_last_col = _edge_masks(rows, cols)
    frontier_a = visited_a = 1 << (cells - 1 - joined.find(83))  # 'S'
    frontier_b = visited_b = 1 << (cells - 1 - joined.find(69))  # 'E'
    dist_a = dist_b = 0
    size_a = size_b = 1
    while frontier_a and frontier_b:
        if size_a <= size_b:
            frontier_a = (
                ((frontier_a & not_last_col) >> 1)
                | ((frontier_a & not_first_col) << 1)
                | (frontier_a >> cols)
                | (frontier_a << cols)
            ) & open_mask & ~visited_a
            dist_a += 1
            if frontier_a & visited_b:
                return dist_a + dist_b
            visited_a |= frontier_a
            size_a = frontier_a.bit_count()
        else:
            frontier_b = (
                ((frontier_b & not_last_col) >> 1)
                | ((frontier_b & not_first_col) << 1)
                | (frontier_b >> cols)
                | (frontier_b << cols)
            ) & open_mask & ~visited_b
            dist_b += 1
            if frontier_b & visited_a:
                return dist_a + dist_b
            visited_b |= frontier_b
            size_b = frontier_b.bit_count()
    return -1


def _solve_cells(grid_rows, joined, rows, cols):
    # Flat grid padded with a wall border, so neighbour offsets never need
    # bounds checks. Visited cells are marked in place, one byte per side
    # (65 from S, 66 from E); walls stay 35 ('#'). The two sides swap
    # roles whenever the other frontier is smaller, so one expansion loop
    # serves both.
    width = cols + 2
    grid = bytearray(b"#" * (width * (rows + 2)))
    for r, row in enumerate(grid_rows):
        start = (r + 1) * width + 1
        grid[start:start + cols] = row
    sr, sc = divmod(joined.find(83), cols)
    gr, gc = divmod(joined.find(69), cols)
    start = (sr + 1) * width + sc + 1
    goal = (gr + 1) * width + gc + 1
    grid[start] = 65
    grid[goal] = 66
    frontier_a, frontier_b = [start], [goal]
    dist_a = dist_b = 0
    mark_a, mark_b = 65, 66
    while frontier_a and frontier_b:
        if len(frontier_a) > len(frontier_b):
            frontier_a, frontier_b = frontier_b, frontier_a
            dist_a, dist_b = dist_b, dist_a
            mark_a, mark_b = mark_b, mark_a
        nxt = []
        append = nxt.append
        for cell in frontier_a:
            nb = cell - 1
            byte = grid[nb]
            if byte != 35 and byte != mark_a:
                if byte == mark_b:
                    return dist_a + dist_b + 1
                grid[nb] = mark_a
                append(nb)
            nb = cell + 1
            byte = grid[nb]
            if byte != 35 and byte != mark_a:
                if byte == mark_b:
                    return dist_a + dist_b + 1
                grid[nb] = mark_a
                append(nb)
            nb = cell - width
            byte = grid[nb]
            if byte != 35 and byte != mark_a:
                if byte == mark_b:
                    return dist_a + dist_b + 1
                grid[nb] = mark_a
                append(nb)
            nb = cell + width
            byte = grid[nb]
            if byte != 35 and byte != mark_a:
                if byte == mark_b:
                    return dist_a + dist_b + 1
                grid[nb] = mark_a
                append(nb)
        frontier_a = nxt
        dist_a += 1
    return -1


def solve_maze(grid_rows, rows, cols):
    joined = b"".join(grid_rows)
    cells = rows * cols
    # Cheap strided sample first: a grid that samples under half open is a
    # corridor maze, so skip building the bitmask it would not use. The
    # odd stride keeps the sample from landing on one column parity.
    sample = joined[::(cells // 1024) | 1]
    if sample.count(35) * 2 > len(sample):
        return _solve_cells(grid_rows, joined, rows, cols)
    open_mask = int(joined.translate(_TO_BITS), 2)
    if open_mask.bit_count() * 100 >= _BITSET_MIN_OPEN_PCT * cells:
        return _solve_bitset(joined, open_mask, rows, cols)
    return _solve_cells(grid_rows, joined, rows, cols)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = next(n for n in os.listdir(in_dir) if n.endswith(".in"))
    with open(os.path.join(in_dir, name), "rb") as fh:
        lines = fh.read().split(b"\n")
    total = int(lines[0])
    answers = []
    idx = 1
    for _ in range(total):
        rows, cols = map(int, lines[idx].split())
        idx += 1
        answers.append(str(solve_maze(lines[idx:idx + rows], rows, cols)))
        idx += rows
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, name[:-3] + ".out"), "w") as fh:
        fh.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
