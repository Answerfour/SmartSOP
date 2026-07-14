"""Test WebRTC offer endpoint"""
import json
import urllib.request
import urllib.error

url = "http://localhost:8000/webrtc/offer"

# Simple SDP offer with video media section
sdp = (
    "v=0\r\n"
    "o=- 1 1 IN IP4 0.0.0.0\r\n"
    "s=-\r\n"
    "t=0 0\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
    "c=IN IP4 0.0.0.0\r\n"
    "a=mid:0\r\n"
    "a=ice-ufrag:test1234\r\n"
    "a=ice-pwd:testpassword12345678\r\n"
    "a=setup:actpass\r\n"
    "a=sendonly\r\n"
    "a=rtpmap:96 VP8/90000\r\n"
    "a=rtcp-fb:96 nack\r\n"
)

payload = json.dumps({
    "session_id": "test-debug-001",
    "sdp": sdp,
    "type": "offer"
}).encode()

req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})

try:
    resp = urllib.request.urlopen(req)
    print(f"OK: {resp.status}")
    print(resp.read().decode())
except urllib.error.HTTPError as e:
    print(f"HTTP Error: {e.code}")
    body = e.read().decode()
    print(f"Body: {body}")
