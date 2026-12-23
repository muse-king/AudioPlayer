from app import HOST, PORT, app


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False, threaded=True)
