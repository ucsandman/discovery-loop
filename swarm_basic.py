"""Basic capacity-feasible CVRP starter. No local search or published solutions."""


def construct(demand, capacity, distances):
    pending = set(range(1, len(demand)))
    routes = []
    while pending:
        route = []
        remaining = capacity
        current = 0
        while pending:
            feasible = [c for c in pending if demand[c] <= remaining]
            if not feasible:
                break
            current = min(feasible, key=lambda c: (distances[current, c], c))
            remaining -= demand[current]
            route.append(current)
            pending.remove(current)
        if not route:
            raise ValueError("infeasible demand")
        routes.append(route)
    return routes


if __name__ == "__main__":
    import argparse
    import json

    from verify import dist_matrix, load_instance

    parser = argparse.ArgumentParser()
    for name in ("target", "time", "seed", "out"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    data = load_instance(args.target)
    solution = construct(data["demand"], data["capacity"], dist_matrix(data["coords"]))
    with open(args.out, "w", encoding="utf-8") as output:
        json.dump({"routes": solution}, output)
