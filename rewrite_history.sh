#!/bin/sh

git filter-branch --env-filter '
OLD_EMAIL_1="ujjwalm29@gmail.com"
OLD_EMAIL_2="ujjwalm29@vt.edu"
OLD_EMAIL_3="youremail@example.com"
CORRECT_NAME="Atharv bhavsar"
CORRECT_EMAIL="atharvbhavsar99@gmail.com"

if [ "$GIT_COMMITTER_EMAIL" = "$OLD_EMAIL_1" ] || [ "$GIT_COMMITTER_EMAIL" = "$OLD_EMAIL_2" ] || [ "$GIT_COMMITTER_EMAIL" = "$OLD_EMAIL_3" ]
then
    export GIT_COMMITTER_NAME="$CORRECT_NAME"
    export GIT_COMMITTER_EMAIL="$CORRECT_EMAIL"
fi
if [ "$GIT_AUTHOR_EMAIL" = "$OLD_EMAIL_1" ] || [ "$GIT_AUTHOR_EMAIL" = "$OLD_EMAIL_2" ] || [ "$GIT_AUTHOR_EMAIL" = "$OLD_EMAIL_3" ]
then
    export GIT_AUTHOR_NAME="$CORRECT_NAME"
    export GIT_AUTHOR_EMAIL="$CORRECT_EMAIL"
fi
' --tag-name-filter cat -- --branches --tags
