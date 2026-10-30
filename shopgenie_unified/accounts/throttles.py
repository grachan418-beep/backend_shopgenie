from rest_framework.throttling import AnonRateThrottle


class WorkerLoginThrottle(AnonRateThrottle):
    scope = "worker_login"
