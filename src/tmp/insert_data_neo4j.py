from py2neo import Graph
import csv


def insert_csv(g, csv_path, label):
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            g.run(
                f'CREATE (n:`{label}` {{name:$name, age:$age, city:$city}})',
                name=row["name"],
                age=int(row["age"]),
                city=row["city"]
            )


if __name__ == "__main__":
    g = Graph("bolt://127.0.0.1:7687", auth=("neo4j", "zq19971019"))
    insert_csv(g, "src/tmp/data.csv", "学生")