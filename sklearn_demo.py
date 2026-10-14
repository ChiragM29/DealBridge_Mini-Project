"""Step 0 practice: pandas + scikit-learn on a built-in dataset (no download needed).

We predict whether a tumour is malignant. The workflow is exactly what we'll use later
for the credit-risk model: load -> split -> train -> evaluate.

Run:  python sklearn_demo.py
"""
import pandas as pd
from sklearn.datasets import load_breast_cancer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

data = load_breast_cancer(as_frame=True)
df = data.frame
print("Rows, columns:", df.shape)
print(df.head(3).iloc[:, :5], "\n")

X = df.drop(columns="target")
y = df["target"]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)

model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
model.fit(X_train, y_train)

pred = model.predict(X_test)
proba = model.predict_proba(X_test)[:, 1]
print("Confusion matrix:\n", confusion_matrix(y_test, pred))
print(classification_report(y_test, pred))
print("AUC:", round(roc_auc_score(y_test, proba), 3))
