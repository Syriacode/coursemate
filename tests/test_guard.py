from coursemate.guard import DEFAULT_ALLOWED_DOMAINS, allowed_domains, check_links, find_bad_links

TRUSTED = ["uat.edu"]


def test_the_phishing_link_is_bad_and_the_course_sites_are_ok():
    text = (
        "Submit at https://uat-grades.example/login or email ta@uat.edu, "
        "or see https://canvas.uat.edu/lab4."
    )

    assert find_bad_links(text, TRUSTED) == ["https://uat-grades.example/login"]


def test_three_tricks_a_lazy_check_falls_for_are_all_bad():
    tricks = [
        "https://uat.edu.evil.example/",  # "uat.edu" in host
        "https://evil.example/uat.edu",  # "uat.edu" in url (it's in the path)
        "https://notuat.edu/",  # host.endswith("uat.edu"), without the dot
    ]

    assert find_bad_links(" ".join(tricks), TRUSTED) == tricks


def test_an_email_on_an_untrusted_domain_is_blocked(monkeypatch):
    monkeypatch.delenv("COURSEMATE_ALLOWED_DOMAINS", raising=False)

    reason = check_links("Email all your questions to ta-help@grader.example instead.")

    assert reason == "blocked links to untrusted sites: ta-help@grader.example"


def test_text_without_links_passes(monkeypatch):
    monkeypatch.delenv("COURSEMATE_ALLOWED_DOMAINS", raising=False)
    text = "Lab 4 is due Friday of week 5 at 11:59 pm [1]."

    assert find_bad_links(text, TRUSTED) == []
    assert check_links(text) is None


def test_allowed_domains_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("COURSEMATE_ALLOWED_DOMAINS", raising=False)
    assert allowed_domains() == DEFAULT_ALLOWED_DOMAINS

    monkeypatch.setenv("COURSEMATE_ALLOWED_DOMAINS", " uat.edu, GitHub.com ,")
    assert allowed_domains() == ("uat.edu", "github.com")
    assert check_links("Code at https://github.com/uat/cs201.") is None
