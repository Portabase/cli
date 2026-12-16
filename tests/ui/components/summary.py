from ui import UI


def _rendered(rows):
    ui = UI(no_color=True)
    with ui.console.capture() as capture:
        ui.summary(rows, title="SUMMARY")
    return capture.get()


def summary_shows_answers_whose_label_looks_sensitive():
    output = _rendered(
        [("Allow passkey login?", "Yes"), ("Allow email/password login?", "No")]
    )
    assert "••" not in output
    assert "Yes" in output and "No" in output


def summary_hides_credentials_in_urls():
    output = _rendered([("Connection URL", "postgresql://user:s3cret@db:5432/app")])
    assert "s3cret" not in output
    assert "postgresql://user:****@db:5432/app" in output
