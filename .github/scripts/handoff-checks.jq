[ .[].check_runs[] | select(.app.slug == "github-actions" and .head_sha == $sha) ] |
length > 0 and all(.[]; .status == "completed" and .conclusion == "success")
