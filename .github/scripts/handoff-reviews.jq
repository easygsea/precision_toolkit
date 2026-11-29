[ .[][] | select(.user.type == "User") |
  select(.state == "APPROVED" or .state == "CHANGES_REQUESTED" or .state == "DISMISSED") ] |
group_by(.user.login) | map(max_by(.submitted_at // "")) |
any(.[]; .state == "APPROVED" and .commit_id == $sha) and
all(.[]; .state != "CHANGES_REQUESTED")
