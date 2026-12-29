# Zenith ML

This folder holds training and evaluation code. It is kept separate from the API and the UI. Shared feature code lives in `backend/app/ml_features.py`, so training and inference compute features the same way.

## What is real today

| Component | Type | Status |
|---|---|---|
| Sentence Transformers `all-MiniLM-L6-v2` | Pretrained model, used as-is (no fine-tuning) | Used when `sentence-transformers` is installed (worker image). Otherwise a deterministic hashing embedder is used and labelled `hashing-v1-384`. |
| LLM question generation (Anthropic Claude via `LLM_PROVIDER=anthropic`) | API-based generation | Used only when `ANTHROPIC_API_KEY` is set (or, for local development, `LLM_USE_CLI_PROFILE=true` after `ant auth login`). Every output goes through structural validation, SymPy checks and duplicate detection. |
| Template generators (QA, DI tables) | Deterministic programs | Answers are computed by the program and re-checked with SymPy. |
| Topic classifier | Keyword rules over the version-controlled taxonomy | Transparent baseline. Evaluate with `evaluate.py classifier`. |
| Knowledge tracing | Bayesian Knowledge Tracing with **fixed priors** (not fitted) | Active. |
| Weakness prediction | Statistical baseline (Beta-smoothed accuracy, recency, time, repeated mistakes) | Active and explainable. |
| Weakness models: Logistic Regression, Random Forest, XGBoost | Custom-trained | Trained by `train_weakness.py` **on real attempt data**. They are blended into predictions only after evaluation and explicit activation. |
| PaddleOCR / TrOCR / pix2tex | Pretrained OCR models | Optional (`requirements-ml.txt`). Results are best-effort and low-confidence pages are flagged. |

No model has been trained or evaluated on real users yet. That needs real usage data. Run the scripts below once enough attempts exist. Metrics are stored in `model_evaluations` and shown in the app (`GET /api/v1/ml/models`). Do not quote any numbers before that.

## Weakness models

```bash
cd backend
python ../ml/train_weakness.py --synthetic           # smoke-test the pipeline on simulated students (never activated)
python ../ml/train_weakness.py                       # train on real data (needs >= 200 snapshots from >= 10 users)
python ../ml/train_weakness.py --activate            # activate the best model only if its validation ROC-AUC beats the baseline by 0.01
```

- **Label:** accuracy on the next 5 attempts of the topic is below 50%.
- **Features:** computed from history before the cutoff only.
- **Splits:** grouped by user into 70% train, 15% validation and 15% test. No student appears in more than one split.
- **Selection:** by validation ROC-AUC. The test split is reported once.
- **Metrics:** Accuracy, Precision, Recall, F1 and ROC-AUC, recorded against the statistical baseline.

## Retrieval, classification and recommendation evaluation

Label files are written by people:

```jsonc
// retrieval_labels.json
[{"query": "successive percentage change", "subject": "QA", "relevant_chunk_ids": ["<uuid>", "<uuid>"]}]
// classifier_labels.json
[{"text": "A train 120 m long crosses a pole...", "topic_code": "QA.ARITH.TSD"}, {"text": "Laplace transform...", "topic_code": "OUT_OF_SCOPE"}]
```

```bash
python ../ml/evaluate.py retrieval --labels retrieval_labels.json --user-id <uuid> --k 5        # Precision@K / Recall@K
python ../ml/evaluate.py classifier --labels classifier_labels.json                              # accuracy / macro P, R, F1
python ../ml/evaluate.py recommendations --database-url postgresql+psycopg://... --k 5           # Precision@K / Recall@K of weak-topic flags
```

## PyTorch

PyTorch is used through the pretrained models above: Sentence Transformers, TrOCR and pix2tex. No custom PyTorch model is trained in this repository yet. A deep knowledge-tracing model would be the natural next step once there is enough attempt data to beat BKT.
