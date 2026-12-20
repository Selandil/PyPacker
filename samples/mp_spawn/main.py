"""多进程 spawn 样例：入口按 PyInstaller 要求调用 freeze_support()。"""
import multiprocessing as mp


def square(x):
    return x * x


def worker(q):
    q.put("worker-ok")


def main():
    with mp.Pool(2) as pool:
        print("pool:", pool.map(square, [1, 2, 3, 4]))
    q = mp.Queue()
    p = mp.Process(target=worker, args=(q,))
    p.start()
    p.join()
    print("process exitcode:", p.exitcode, "msg:", q.get())
    q.close()


if __name__ == "__main__":
    mp.freeze_support()
    main()
