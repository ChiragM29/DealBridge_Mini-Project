// Every page of the website and who may see it. Pages inside /app need a login; each opens only for the roles whose menu lists it;
// a person with a temporary password from their administrator sees only My account until they choose their own; the Admin page is
// for each company's administrators.
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import Shell from "./components/Shell";
import { Spinner } from "./components/ui";
import { ROLE_NAV } from "./lib";
import Account from "./pages/Account";
import Admin from "./pages/Admin";
import Approvals from "./pages/Approvals";
import Audit from "./pages/Audit";
import Contracts from "./pages/Contracts";
import Deal from "./pages/Deal";
import Deals from "./pages/Deals";
import Home from "./pages/Home";
import How from "./pages/How";
import Insights from "./pages/Insights";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Quotes from "./pages/Quotes";
import Requisitions from "./pages/Requisitions";
import Survey from "./pages/Survey";
import SurveyResults from "./pages/SurveyResults";
import Vendors from "./pages/Vendors";

function RequireLogin({ children }) {
  const { user } = useAuth();
  const location = useLocation();
  if (user === undefined) return <div className="flex h-screen items-center justify-center"><Spinner label="Opening DealBridge..." /></div>;
  if (user === null) return <Navigate to="/login" replace />;
  if (user.must_change && location.pathname !== "/app/account") return <Navigate to="/app/account" replace />;
  return children;
}

function AdminOnly({ children }) {
  const { user } = useAuth();
  return user?.is_admin ? children : <Navigate to="/app" replace />;
}

// A page outside the person's role (an old bookmark, or a tab that followed a switch to another account) opens their Today page
// instead: left open, it would ask the server every few seconds for what the server refuses, and fill the audit log.
function RolePage({ page, children }) {
  const { user } = useAuth();
  return (ROLE_NAV[user?.role] || []).includes(page) ? children : <Navigate to="/app" replace />;
}
const only = (page, element) => <RolePage page={page}>{element}</RolePage>;

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/how" element={<How />} />
      <Route path="/login" element={<Login />} />
      <Route path="/survey" element={<Survey />} />
      <Route path="/app" element={<RequireLogin><Shell /></RequireLogin>}>
        <Route index element={<Home />} />
        <Route path="requisitions" element={only("requisitions", <Requisitions />)} />
        <Route path="deals" element={only("deals", <Deals />)} />
        <Route path="deals/:id" element={only("deals", <Deal />)} />
        <Route path="approvals" element={only("approvals", <Approvals />)} />
        <Route path="insights" element={only("insights", <Insights />)} />
        <Route path="audit" element={only("audit", <Audit />)} />
        <Route path="quotes" element={only("quotes", <Quotes />)} />
        <Route path="vendors" element={only("vendors", <Vendors />)} />
        <Route path="contracts" element={only("contracts", <Contracts />)} />
        <Route path="survey" element={only("survey", <SurveyResults />)} />
        <Route path="account" element={<Account />} />
        <Route path="admin" element={<AdminOnly><Admin /></AdminOnly>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
