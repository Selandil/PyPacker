"""第三方库样例：依赖 openpyxl（pip install openpyxl）。"""
import openpyxl


def main():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "PyPacker"
    print("openpyxl", openpyxl.__version__, "A1 =", ws["A1"].value)


if __name__ == "__main__":
    main()
