def calc(w, z):
    if z == "domestic":
        r = w * 0.5
        if r < 4:
            r = 4
        r = round(r, 2)
        return r
    elif z == "international":
        r = w * 1.5
        if r < 12:
            r = 12
        r = round(r, 2)
        return r
    elif z == "express":
        r = w * 2.5
        if r < 20:
            r = 20
        r = round(r, 2)
        return r
