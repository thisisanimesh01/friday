from unittest.mock import Mock

from friday.macos import media_capture


def test_capture_requires_matching_unexpired_single_use_grant(monkeypatch):
    desktop = Mock(return_value=False)
    permission = Mock(return_value={"granted": False})
    monkeypatch.setattr(media_capture, "is_protected_content_visible_on_screen", desktop)
    monkeypatch.setattr(media_capture, "check_screen_recording_permission", permission)
    media_capture.revoke_capture_authorization()
    args = dict(mode="region", region=(1, 2, 3, 4))
    assert media_capture.capture_screen(**args)["status"] == "authorization_required"
    expired = media_capture.issue_single_use_capture_authorization(**{
        "mode": "region", "geometry": args["region"], "timeout_s": -1,
    })
    assert media_capture.capture_screen(**args, auth_token=expired.nonce)["status"] == "authorization_required"
    token = media_capture.issue_single_use_capture_authorization("region", geometry=args["region"])
    assert media_capture.capture_screen(**args, auth_token="wrong")["status"] == "authorization_required"
    assert media_capture.capture_screen(**args, auth_token=token.nonce, display_index=2)["status"] == "authorization_required"
    desktop.assert_not_called()
    permission.assert_not_called()
    assert media_capture.capture_screen(**args, auth_token=token.nonce)["status"] == "permission_denied"
    assert media_capture.capture_screen(**args, auth_token=token.nonce)["status"] == "authorization_required"
    permission.assert_called_once()
    media_capture.revoke_capture_authorization()
