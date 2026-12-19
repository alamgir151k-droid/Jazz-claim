import requests
from config import API_BASE


def call(endpoint, payload=None, timeout=30):
    try:
        r = requests.post(
            f"{API_BASE}/{endpoint}",
            json=payload or {},
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )
        return r.json()
    except Exception as e:
        return {"success": False, "message": f"Network error: {e}", "data": None}


def send_otp(number):
    return call("send_otp", {"number": number})


def verify_otp(number, otp):
    return call("verify_otp", {"number": number, "otp": otp})


def check_rewards(number):
    return call("check_rewards", {"number": number})


def claim_reward(number):
    return call("claim_reward", {"number": number})


def my_number(number):
    return call("my_numbers", {"number": number})


def toggle_auto(number):
    return call("toggle_auto_claim", {"number": number})


def logout(number):
    return call("logout", {"number": number})


def rewards_list():
    return call("rewards_list", {})
