"""CLI tối thiểu để lập chỉ mục ảnh local cho Visual Retrieval."""
import argparse

from .visual.indexing import index_manifest


def main(argv=None):
    parser = argparse.ArgumentParser(prog="trustrag-visual")
    sub = parser.add_subparsers(dest="command", required=True)
    index = sub.add_parser("index", help="encode ảnh trong manifest và upsert vào Qdrant local")
    index.add_argument("--manifest", required=True)
    index.add_argument("--qdrant-path", default="store/visual-qdrant")
    index.add_argument("--collection", default="visual_images_v1")
    args = parser.parse_args(argv)
    count = index_manifest(args.manifest, args.qdrant_path, args.collection)
    print(f"Đã lập chỉ mục {count} ảnh vào {args.collection}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
