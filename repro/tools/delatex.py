"""Rewrite the report's display equations as plain code blocks so the file is
readable in any Markdown viewer (no LaTeX renderer required)."""

import re

PATH = "deliverables/复现报告.md"

REPL = {
    1: """```
U_model(t) = U0 - I*R0 - I*R1*(1 - exp(-t/tau1)) - I*R2*(1 - exp(-t/tau2))
```""",
    2: """```
theta_hat = argmin_theta  sum_k [ U_measured(t_k) - U_model(t_k, theta) ]^2
```""",
    3: """```
Z(j*w) = R0 + R1/(1 + j*w*R1*C1) + R2/(1 + j*w*R2*C2),      w = 2*pi*f
```""",
    4: """```
Z_abs  ∝  1 / C_nominal        =>        Z_norm(f) = Z_raw(f) * C_nominal
```""",
    5: """```
SOC_parabola = (SOC_raw - 50)^2          (SOC in percent)
```""",
    6: """```
Phi(X) = [ 1, x1, ..., xn,  x1^2, x1*x2, ..., xn^2 ]        n = 5  ->  21 列
```""",
    7: """```
J(W) = || Y - Phi(X) W ||^2  +  alpha * || W ||^2
```""",
    8: """```
W_ridge = ( Phi(X)^T Phi(X) + alpha * I )^-1  Phi(X)^T Y
```""",
    9: """```
w_i = 1 / ( p(y_i) + eps )          p = 训练集 SOH 标签的核密度估计
```""",
    10: """```
J(W) = sum_i w_i * ( y_i - Phi(X_i) W )^2  +  alpha * || W ||^2
```""",
    11: """```
Z(100 Hz) = R0 + (0.0063 - 0.0791j) * R1 + (0.000000 - 0.000011j) * R2
Z(  1 Hz) = R0 + (0.9845 - 0.1237j) * R1 + (0.000001 - 0.001061j) * R2
```""",
    12: """```
Z100'  ≈ R0 + 0.006*R1        Z100'' ≈ -0.079*R1
Z1'    ≈ R0 + 0.985*R1        Z1''   ≈ -0.124*R1
```""",
}

text = open(PATH, encoding="utf-8").read()
blocks = list(re.finditer(r"\$\$(.+?)\$\$", text, re.S))
assert len(blocks) == len(REPL), (len(blocks), len(REPL))

out = []
pos = 0
for i, m in enumerate(blocks, start=1):
    out.append(text[pos:m.start()])
    out.append(REPL[i])
    pos = m.end()
out.append(text[pos:])
new = "".join(out)

# a couple of inline math leftovers
new = new.replace("$U_0$", "U0").replace("$R_0$", "R0").replace("$R_1,C_1$", "R1,C1")
new = new.replace("$R_2,C_2$", "R2,C2").replace("$\\tau_1=R_1C_1$", "tau1 = R1*C1")
new = new.replace("$\\tau_2=R_2C_2$", "tau2 = R2*C2").replace("$\\theta$", "theta")
new = new.replace("$R_i>0,\\ C_i>0$", "R_i > 0, C_i > 0")
new = new.replace("$[R_0,R_1,C_1,R_2,C_2]$", "[R0,R1,C1,R2,C2]")
new = new.replace("$[R_0,R_1,\\tau_1,R_2,\\tau_2]$", "[R0,R1,tau1,R2,tau2]")
new = new.replace("$C=\\tau/R$", "C = tau/R")
new = new.replace("$Z'_{100},Z''_{100}$", "Z100', Z100''")
new = new.replace("$Z'_{1},Z''_{1}$", "Z1', Z1''")
new = new.replace("$Z_{abs}$", "Z_abs").replace("$C_{nominal}$", "C_nominal")
new = new.replace("$\\Phi^T\\Phi$", "Phi^T Phi")
new = new.replace("$Z\\times C_{nominal}$", "Z x C_nominal")
new = new.replace("$(SOC-50)^2$", "(SOC-50)^2")
new = new.replace("$\\alpha$", "alpha").replace("$\\epsilon$", "eps")
new = new.replace("$\\tau$", "tau").replace("$\\tau_2\\approx 110$ s", "tau2 ≈ 110 s")
new = new.replace("$1-e^{-5/110}\\approx 4.5\\%$", "1-exp(-5/110) ≈ 4.5%")
new = new.replace("$R_0$、$R_1$", "R0、R1")
new = new.replace("$R_2$", "R2").replace("$R_1$", "R1").replace("$R_0$", "R0")
new = new.replace("$R_1$", "R1")
new = new.replace("$C_1$", "C1").replace("$C_2$", "C2")
new = new.replace("$\\theta=[R_0,R_1,C_1,R_2,C_2]$", "[R0,R1,C1,R2,C2]")
new = new.replace("$\\hat\\theta$", "theta_hat")
new = new.replace("$O(N^3)$", "O(N^3)")
new = new.replace("$10^{-3}$", "1e-3").replace("$10^{-1}$", "1e-1")
new = new.replace("$\\{10^{-3},10^{-2},\\dots,10^{2},10^{3}\\}$",
                  "{1e-3, 1e-2, ..., 1e2, 1e3}")
new = new.replace("$\\{10^{-3},10^{-2},\\dots,10^{2},10^{3}\\}$",
                  "{1e-3, 1e-2, ..., 1e2, 1e3}")
new = new.replace("$x_1,\\dots,x_n$", "x1,...,xn")
new = new.replace("$p(y)$", "p(y)").replace("$p(y_i)$", "p(y_i)")
new = new.replace("$\\epsilon$", "eps")
new = new.replace("$\\times$", "x")
new = new.replace("$Z'_{100},Z''_{100},Z'_1,Z''_1,SOC_{parabola}$",
                  "[Z100', Z100'', Z1', Z1'', SOC_parabola]")
new = new.replace("$X=[Z'_{100},Z''_{100},Z'_1,Z''_1,SOC_{parabola}]$",
                  "X = [Z100', Z100'', Z1', Z1'', SOC_parabola]")

left = re.findall(r"\$[^$\n]{1,60}\$", new)
open(PATH, "w", encoding="utf-8").write(new)
print("rewrote", PATH)
print("remaining inline $...$ :", left[:20])
