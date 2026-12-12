import csv
from pathlib import Path
import pickle

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline


BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "orders_dataset.csv"
MODEL_PATH = BASE_DIR / "models" / "order_priority_model.pkl"


def load_dataset(csv_path: Path) -> tuple[list[str], list[str]]:
    descriptions: list[str] = []
    priorities: list[str] = []
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            desc = (row.get("product_description") or "").strip()
            prio = (row.get("priority") or "").strip()
            if desc and prio:
                descriptions.append(desc)
                priorities.append(prio)
    return descriptions, priorities


def train_and_save_model() -> Path:
    """Tiền xử lý với TfidfVectorizer, huấn luyện LogisticRegression và lưu ra file .pkl."""
    X, y = load_dataset(DATA_PATH)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    pipeline = Pipeline(
        [
            (
                "vectorizer",
                TfidfVectorizer(
                    lowercase=True,
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                    max_features=3000,
                ),
            ),
            (
                "classifier",
                LogisticRegression(
                    max_iter=1000,
                    random_state=42,
                    class_weight="balanced",
                ),
            ),
        ]
    )

    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print(f"Validation Accuracy: {acc:.2%}")
    print(classification_report(y_test, y_pred, zero_division=0))

    # Fit lại trên toàn bộ tập dữ liệu để tăng độ phủ từ vựng khi triển khai
    pipeline.fit(X, y)

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with MODEL_PATH.open("wb") as f:
        pickle.dump(pipeline, f)

    print(f"Saved trained model pipeline to: {MODEL_PATH}")
    return MODEL_PATH


if __name__ == "__main__":
    train_and_save_model()
