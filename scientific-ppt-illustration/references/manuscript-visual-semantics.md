# Manuscript visual semantics

Use `scripts/manuscript_visual_semantics.py` to build a bounded index from a supplied manuscript DOCX, optional Supporting Information DOCX and an existing PPTX. It records paragraph locations, Figure/Scheme/Table mentions, panel letters, canonical scientific entities and slide mentions.

```powershell
python scripts/manuscript_visual_semantics.py article.docx visual-semantics.json --supporting SI.docx --figure figure.pptx
```

The same analysis can be stored during `paper_series.py register` with `visual_semantics.manuscript` and optional `visual_semantics.supporting`. Entity aliases are resolved through `scientific_entities.py`, while the source locations remain available for review.

The index is an aid for routing and cross-document binding. It does not infer a scientific conclusion, invent a missing panel, or rewrite text.
