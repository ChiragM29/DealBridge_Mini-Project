// Every page of the website and who may see it. Pages inside /app need a login.
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Shell from "./components/Shell";
import { Spinner } from "./components/ui";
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
  if (user === undefined) return <div className="flex h-screen items-center justify-center"><Spinner label="Opening DealBridge..." /></div>;
  if (user === null) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/how" element={<How />} />
      <Route path="/login" element={<Login />} />
      <Route path="/survey" element={<Survey />} />
      <Route path="/app" element={<RequireLogin><Shell /></RequireLogin>}>
        <Route index element={<Home />} />
        <Route path="requisitions" element={<Requisitions />} />
        <Route path="deals" element={<Deals />} />
        <Route path="deals/:id" element={<Deal />} />
        <Route path="approvals" element={<Approvals />} />
        <Route path="insights" element={<Insights />} />
        <Route path="audit" element={<Audit />} />
        <Route path="quotes" element={<Quotes />} />
        <Route path="vendors" element={<Vendors />} />
        <Route path="contracts" element={<Contracts />} />
        <Route path="survey" element={<SurveyResults />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
