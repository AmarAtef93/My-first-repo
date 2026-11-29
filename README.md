# My First Repo

My first GitHub repository: a place to learn Git and GitHub and to keep small projects.

## About

Maintained by **Amar Atef** ([@AmarAtef93](https://github.com/AmarAtef93)).

## What's here

| File | Purpose |
|------|---------|
| `index.html` | **Nursing Supervisor Toolkit**: a staffing calculator, NHPPD calculator, SBAR handover builder and supervisor rounds checklist. Open it in any browser; nothing to install. |
| `README.md` | This page: what the repo is and how to use it |
| `.gitignore` | Tells Git which files to leave out (system junk, editor settings, secrets) |

## Getting started

Clone the repository to your computer:

```bash
git clone https://github.com/AmarAtef93/My-first-repo.git
cd My-first-repo
```

## Everyday Git workflow

```bash
git pull                      # get the latest changes
git checkout -b my-change     # start a new branch for your work
# ...edit files...
git add .                     # stage your changes
git commit -m "Describe what you changed"
git push -u origin my-change  # upload the branch, then open a pull request on GitHub
```

## Roadmap

- [x] Create the repository
- [x] Write a proper README
- [x] Add a `.gitignore`
- [x] Add a first project (Nursing Supervisor Toolkit)
- [ ] Publish the toolkit with GitHub Pages
- [ ] Adjust the default unit ratios to match hospital policy
