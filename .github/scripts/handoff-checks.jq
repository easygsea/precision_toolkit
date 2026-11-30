[ .[].check_runs[] | select(.app.slug == "github-actions" and .head_sha == $sha) ] as $runs |
all("lint-and-python-tests", "workflow-tests"; . as $name |
  [ $runs[] | select(.name == $name) ] |
  length > 0 and all(.[]; .status == "completed" and .conclusion == "success"))
