# Financial-Reports-Multimodal-RAG

*Work in progress: the program and its tests are here, nothing is measured yet.*

Annual reports hold their answers in tables, and a wrong but confident number is the most expensive mistake a
question-answering program can make. This one keeps tables whole, lets the language model only read, does the arithmetic
in Python, and shows the page and the row of every number; if one number is missing, the answer is "not found".

*Independent portfolio work with public documents; nothing here is a system or data of an employer, and it is not
investment advice.*

```bash
git clone https://github.com/ozeripek84/Financial-Reports-Multimodal-RAG.git && cd Financial-Reports-Multimodal-RAG
ollama pull qwen3.5:4b
uv run finreport ask "What was the working capital ratio of Corning at the end of fiscal 2022?"
```
