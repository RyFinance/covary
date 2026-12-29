from experiments.liquid_challenge import world, evaluate, save

if __name__ == "__main__":
    rows = []
    for case in ("noise", "shared", "linear", "product", "regime", "break", "volume"):
        for seed in range(96000, 96016):
            p = world(case, seed)
            for v in (2, 3, 4):
                rows.append(dict(case=case, **evaluate(p, seed, v)))
    save(rows, "challenger")
