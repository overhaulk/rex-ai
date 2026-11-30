# Publish REX-AI on GitHub

The project has two deployable parts. GitHub Pages serves the recorded browser demo. The tagged GitHub Release distributes the Windows CLI as a source archive and checksum. See [Windows deployment](DEPLOYMENT.md) for live analysis and LM Studio setup.

## Configure the repository

Create a public repository with `main` as its default branch, then push the reviewed history. In the repository's Pages settings, select **GitHub Actions** for the publishing source. The [Demo site workflow](../.github/workflows/pages.yml) builds the page from two public snapshots and deploys it to GitHub Pages. [GitHub Pages workflow setup](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

The [Windows CI workflow](../.github/workflows/ci.yml) runs the unit and isolation tests, builds and verifies the release archive, and replays the benchmark from the extracted archive. Live Ghidra, LIEF, and LM Studio tests use a Windows workstation with those tools installed.

## Publish a version

Update the package version, changelog, and release documentation together. Run the local checks, then build and verify the two release files:

```powershell
python -m unittest discover -s tests -v
python scripts/build_release.py
python scripts/verify_release.py dist/rex-ai-0.1.0.zip
```

Create and push the release tag from the verified `main` commit. Publish notes, archive, and checksum on the same release:

```powershell
git tag -a v0.1.0 -m 'REX-AI 0.1.0'
git push origin v0.1.0
gh release create v0.1.0 dist/rex-ai-0.1.0.zip dist/rex-ai-0.1.0.zip.sha256 --verify-tag --title 'REX-AI 0.1.0' --notes-file docs/RELEASE.md
```

After publication, check the Windows CI run, the public Pages URL, and both release downloads. The browser demo should switch between `E1` and `E2` and show six task results for each benchmark policy. The deployment guide describes how to verify the ZIP checksum and reproduce the CLI demos.

Use a new version and tag for subsequent changes to a published release. The [changelog](../CHANGELOG.md) records user-visible changes.
