import socket, pytest
@pytest.fixture(autouse=True)
def no_network(monkeypatch):
 def blocked(*args,**kwargs): raise AssertionError('network prohibited in tests')
 monkeypatch.setattr(socket.socket,'connect',blocked)
