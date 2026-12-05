# Publishing glitch-ascii

Goal: anyone can run `pipx install glitch-ascii` (or download a program from GitHub) and use `gascii`.

You do the one-time setup once. After that, every release is one click: publish a GitHub release, and GitHub Actions tests the code, uploads it to PyPI, and builds the Windows/macOS/Linux programs.

## One-time setup

### 1. Put the project on GitHub

Create an empty **public** repository named `glitch-ascii` at <https://github.com/new>, without a README. Then, in the project folder:

```bash
git init
git add .
git commit -m "glitch-ascii 1.2.0"
git branch -M main
git remote add origin https://github.com/Prakash-code-k/glitch-ascii.git
git push -u origin main
```

The **Actions** tab should show the `tests` workflow passing on Windows, macOS and Linux.

### 2. Check the name is free on PyPI

Open <https://pypi.org/project/glitch-ascii/>. **"404 Not Found" means the name is free.** If it's taken, pick another name (e.g. `glitch-ascii-art`) and change `name =` in `pyproject.toml` and the PyPI URL in `.github/workflows/publish.yml`.

### 3. Create a PyPI account

Register at <https://pypi.org/account/register/>, verify your email, and turn on two-factor authentication (PyPI requires it).

### 4. Let GitHub publish for you ("trusted publishing")

No passwords or tokens are needed. On PyPI, go to **Your account → Publishing → Add a new pending publisher → GitHub** and enter:

| Field | Value |
|---|---|
| PyPI Project Name | `glitch-ascii` |
| Owner | `Prakash-code-k` |
| Repository name | `glitch-ascii` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

On GitHub, go to **repo → Settings → Environments → New environment**, name it `pypi` and save. Optionally add yourself as a required reviewer, so each upload waits for your approval.

### 5. Put the website online (GitHub Pages, free)

On GitHub, go to **repo → Settings → Pages**. Under "Build and deployment", choose:

| Setting | Value |
|---|---|
| Source | Deploy from a branch |
| Branch | `main` |
| Folder | `/docs` |

Click **Save**. About a minute later the site is live at **https://prakash-code-k.github.io/glitch-ascii/**, and every push to `main` updates it automatically.

For your own address (e.g. `ascii.yourname.dev`), enter it under **Custom domain** on the same page and add the DNS record GitHub shows.

## Every release

1. Bump the version in **both** `pyproject.toml` (`version = "1.2.1"`) and `glitch_ascii/__init__.py`, update `CHANGELOG.md`, then commit and push.
2. On GitHub, go to **Releases → Draft a new release**. Create the tag `v1.2.1`, give it a title, paste the changelog lines, and click **Publish release**.
3. Watch the **Actions** tab:
   - `publish` runs the tests, builds the package and uploads it to PyPI (about 2 minutes).
   - `binaries` builds `gascii-windows-x64.exe`, `gascii-macos-arm64` and `gascii-linux-x64` and attaches them to the release.
4. Check it worked, from any computer:

   ```bash
   pipx install glitch-ascii    # first time
   pipx upgrade glitch-ascii    # later versions
   gascii
   ```

PyPI never lets you re-upload the same version number, so always bump it, even for a tiny fix.

## Optional: a dry run on TestPyPI first

```bash
pip install build twine
python -m build                       # creates dist/*.whl and dist/*.tar.gz
twine check dist/*
twine upload --repository testpypi dist/*
pipx install --index-url https://test.pypi.org/simple/ --pip-args="--extra-index-url https://pypi.org/simple/" glitch-ascii
```

For TestPyPI you need a separate account at test.pypi.org and an API token (username `__token__`). The same `twine upload dist/*` without `--repository` is the manual way to publish to the real PyPI if you ever skip GitHub Actions.

## Notes on the standalone programs

- They're built by PyInstaller and include Python, so they're about 30–40 MB and start in 1–2 seconds.
- They aren't code-signed, so:
  - **Windows** SmartScreen may warn: click *More info → Run anyway*.
  - **macOS:** right-click → *Open* the first time, or run `xattr -d com.apple.quarantine gascii-macos-arm64`.
- The macOS build is for Apple Silicon (M1 and later). Intel Mac users can use pipx.

## Later: package managers

Once people use it, you can also list it on **winget** (Windows: submit a manifest to `microsoft/winget-pkgs` pointing at the release `.exe`), **Scoop**, or a **Homebrew tap** (`brew install Prakash-code-k/tap/glitch-ascii`). All of them point at the files these workflows already publish.
