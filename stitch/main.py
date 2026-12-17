import heapq
import json
import os
import time
from datetime import datetime, timezone
import functions_framework


def make_json_response(data, status_code=200):
    """한글이 깨지지 않도록 ensure_ascii=False와 CORS 헤더를 포함한 JSON 응답을 생성합니다."""
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Content-Type": "application/json; charset=utf-8",
    }
    return json.dumps(data, ensure_ascii=False), status_code, headers


def manhattan(r1, c1, r2, c2):
    """두 좌표 간의 맨해튼 거리(휴리스틱 h)를 계산합니다."""
    return abs(r1 - r2) + abs(c1 - c2)


def run_astar(rows, cols, walls, start, goal):
    """4방향 이동(비용 1) 기반 A* 길찾기 알고리즘을 수행하고 탐색 과정을 반환합니다."""
    t0 = time.perf_counter()

    start_pos = (int(start[0]), int(start[1]))
    goal_pos = (int(goal[0]), int(goal[1]))
    wall_set = {(int(r), int(c)) for r, c in walls}

    # 시작점이나 도착점이 격자 범위를 벗어나거나 벽인 경우 탐색 불가
    def in_bounds(r, c):
        return 0 <= r < rows and 0 <= c < cols

    if (
        not in_bounds(*start_pos)
        or not in_bounds(*goal_pos)
        or start_pos in wall_set
        or goal_pos in wall_set
    ):
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "found": False,
            "path": [],
            "pathLength": 0,
            "visitedCount": 0,
            "elapsedMs": elapsed_ms,
            "steps": [],
        }

    # Open List(최소 힙): (f, h, 삽입순서, r, c)
    open_heap = []
    seq = 0
    start_h = manhattan(start_pos[0], start_pos[1], goal_pos[0], goal_pos[1])
    heapq.heappush(open_heap, (start_h, start_h, seq, start_pos[0], start_pos[1]))

    # 각 노드까지의 최소 이동 비용(g) 및 경로 역추적용 부모 노드 맵
    g_score = {start_pos: 0}
    parent = {}
    closed = set()
    steps = []

    # 상, 하, 좌, 우 4방향 이동 벡터
    directions = [(-1, 0), (1, 0), (0, -1), (0, 1)]

    found = False
    path = []

    while open_heap:
        f, h, _, r, c = heapq.heappop(open_heap)
        curr = (r, c)

        # 이미 방문(Closed)했거나 더 좋은 경로로 갱신되어 오래된 힙 항목이면 건너뜀
        if curr in closed:
            continue
        curr_g = g_score.get(curr, float("inf"))
        if f - h > curr_g:
            continue

        closed.add(curr)
        added = []

        # 목표 지점 도달 시 부모 노드를 따라 최단 경로 역추적
        if curr == goal_pos:
            steps.append({
                "current": [r, c],
                "g": curr_g,
                "h": h,
                "f": f,
                "added": [],
            })
            trace = curr
            while trace is not None:
                path.append([trace[0], trace[1]])
                trace = parent.get(trace)
            path.reverse()
            found = True
            break

        # 인접 4방향 이웃 노드 탐색
        for dr, dc in directions:
            nr, nc = r + dr, c + dc
            nxt = (nr, nc)

            if not in_bounds(nr, nc) or nxt in wall_set or nxt in closed:
                continue

            tentative_g = curr_g + 1
            if tentative_g < g_score.get(nxt, float("inf")):
                g_score[nxt] = tentative_g
                parent[nxt] = curr
                nh = manhattan(nr, nc, goal_pos[0], goal_pos[1])
                nf = tentative_g + nh
                seq += 1
                heapq.heappush(open_heap, (nf, nh, seq, nr, nc))
                added.append([nr, nc, tentative_g, nh, nf])

        # 현재 노드 탐색 상태 및 새로 Open에 추가/갱신된 이웃 목록 기록
        steps.append({
            "current": [r, c],
            "g": curr_g,
            "h": h,
            "f": f,
            "added": added,
        })

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "found": found,
        "path": path,
        "pathLength": max(0, len(path) - 1) if found else 0,
        "visitedCount": len(closed),
        "elapsedMs": elapsed_ms,
        "steps": steps,
    }


@functions_framework.http
def astar(request):
    """Cloud Run(Functions Framework) HTTP 진입점 함수입니다."""
    # CORS Preflight(OPTIONS) 요청 처리
    if request.method == "OPTIONS":
        cors_headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "3600",
        }
        return ("", 204, cors_headers)

    revision = os.environ.get("K_REVISION", "local")
    service = os.environ.get("K_SERVICE", "astar-navigation")

    # GET 요청: 서버 상태 확인용 JSON 반환
    if request.method == "GET":
        return make_json_response({
            "status": "ok",
            "service": service,
            "revision": revision,
            "algorithm": "A*",
            "time": datetime.now(timezone.utc).isoformat(),
        })

    # POST 요청: A* 길찾기 수행
    if request.method == "POST":
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return make_json_response({"error": "유효한 JSON 요청 본문이 필요합니다."}, 400)

        try:
            rows = int(payload.get("rows", 20))
            cols = int(payload.get("cols", 30))
            walls = payload.get("walls", [])
            start = payload["start"]
            goal = payload["goal"]
        except (KeyError, TypeError, ValueError):
            return make_json_response(
                {"error": "필수 파라미터(rows, cols, walls, start, goal)가 올바르지 않습니다."},
                400,
            )

        result = run_astar(rows, cols, walls, start, goal)
        result["revision"] = revision
        return make_json_response(result, 200)

    return make_json_response({"error": f"지원하지 않는 HTTP 메서드입니다: {request.method}"}, 405)
