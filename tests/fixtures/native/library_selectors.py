import select, selectors, signal, socket, time

for kind in ("SelectSelector", "PollSelector", "KqueueSelector", "EpollSelector", "DefaultSelector"):
    factory = getattr(selectors, kind, None)
    if factory is None:
        continue
    left, right = socket.socketpair()
    with factory() as selector:
        key = selector.register(left, selectors.EVENT_READ, data="left")
        print(key.fileobj is left, key.fd == left.fileno(), key.events, key.data)
        print(selector.select(0), len(selector.get_map()), left in selector.get_map())
        right.send(b"x")
        found = selector.select(5)
        print(len(found), found[0][0] is key, found[0][1])
        selector.modify(left, selectors.EVENT_READ | selectors.EVENT_WRITE, 7)
        found = selector.select()
        print(sum(events for _, events in found), found[0][0].data)
        left.recv(1)
        print([events for _, events in selector.select(1)])
        selector.modify(left, selectors.EVENT_READ, 7)
        start = time.monotonic()
        print(selector.select(0.05), time.monotonic() - start >= 0.04)
        for wrong in (left, "none", -1):
            try:
                selector.register(wrong, selectors.EVENT_READ)
            except (KeyError, ValueError) as error:
                print(type(error).__name__, str(error)[:40].split("<")[0])
        try:
            selector.register(right, 0)
        except ValueError as error:
            print(error)
        right.close()
        print([events for _, events in selector.select(1)], left.recv(1))
        print(selector.unregister(left).data, len(selector.get_map()))
        try:
            selector.unregister(left)
        except KeyError as error:
            print("KeyError")
    print(selector.get_map())
    left.close()
