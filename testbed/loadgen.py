"""Online Boutique load generator (stdlib only). Mixed user sessions, ~RATE req/s per pod.
Every request carries a fresh W3C traceparent so the apps continue one trace per user request."""
import http.client, os, random, threading, time, urllib.parse

HOST = os.environ.get("TARGET", "frontend.ob.svc.cluster.local")
RATE = float(os.environ.get("RATE", "40"))
THREADS = int(os.environ.get("THREADS", "16"))
PRODUCTS = ["OLJCESPC7Z", "66VCHSJNUP", "1YMWWN1N4O", "L9ECAV7KIM", "2ZYFJ3GM2N", "0PUK6V6EV0",
            "LS4PSXUNUM", "9SIQT8TOJO", "6E92ZMYYFZ"]
CURR = ["EUR", "USD", "JPY", "CAD", "GBP", "TRY"]
TASKS = [("index", 1), ("currency", 2), ("product", 10), ("add", 2), ("cart", 3), ("checkout", 1)]
WEIGHTED = [t for t, w in TASKS for _ in range(w)]
CHECKOUT = dict(email="someone@example.com", street_address="1600 Amphitheatre Parkway", zip_code="94043",
                city="Mountain View", state="CA", country="United States",
                credit_card_number="4432801561520454", credit_card_expiration_month="1",
                credit_card_expiration_year="2039", credit_card_cvv="672")


def tp():
    return "00-%032x-%016x-01" % (random.getrandbits(128), random.getrandbits(64))


class User:
    def __init__(self):
        self.conn = None
        self.cookie = ""

    def req(self, method, path, body=None):
        hdr = {"traceparent": tp(), "Connection": "keep-alive"}
        if self.cookie:
            hdr["Cookie"] = self.cookie
        if body is not None:
            body = urllib.parse.urlencode(body)
            hdr["Content-Type"] = "application/x-www-form-urlencoded"
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.conn = http.client.HTTPConnection(HOST, 80, timeout=10)
                self.conn.request(method, path, body=body, headers=hdr)
                r = self.conn.getresponse()
                r.read()
                for k, v in r.getheaders():
                    if k.lower() == "set-cookie" and "shop_session-id" in v:
                        self.cookie = v.split(";")[0]
                if r.getheader("Connection", "").lower() == "close":
                    self.conn.close(); self.conn = None
                return r.status
            except Exception:
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.conn = None
        return 0

    def step(self):
        t = random.choice(WEIGHTED)
        if t == "index":
            self.req("GET", "/")
        elif t == "currency":
            self.req("POST", "/setCurrency", {"currency_code": random.choice(CURR)})
        elif t == "product":
            self.req("GET", "/product/" + random.choice(PRODUCTS))
        elif t == "add":
            p = random.choice(PRODUCTS)
            self.req("POST", "/cart", {"product_id": p, "quantity": random.randint(1, 5)})
        elif t == "cart":
            self.req("GET", "/cart")
        else:
            self.req("POST", "/cart", {"product_id": random.choice(PRODUCTS), "quantity": 1})
            self.req("POST", "/cart/checkout", CHECKOUT)


def worker():
    u = User()
    gap = THREADS / RATE
    nxt = time.time() + random.random() * gap
    while True:
        now = time.time()
        if now < nxt:
            time.sleep(nxt - now)
        nxt += random.expovariate(1.0 / gap)  # Poisson arrivals per thread
        if random.random() < 0.02:
            u = User()  # new session now and then
        u.step()


for _ in range(THREADS):
    threading.Thread(target=worker, daemon=True).start()
while True:
    time.sleep(3600)
